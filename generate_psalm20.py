#!/usr/bin/env python3
"""
Psalm 20 Devotional Voiceover Generator
=======================================

Generates a complete devotional voiceover of Psalm 20 (KJV) mixed with a soft,
prayer-like instrumental pad, and exports it as ``psalm20_voiceover.mp3``.

Pipeline
--------
1.  Build the spoken script: a warm intro, the nine verses of Psalm 20 (KJV)
    with natural pauses between them, and a closing prayer / benediction.
2.  Synthesise the narration with gTTS (Google Text-to-Speech). If gTTS cannot
    reach the network, transparently fall back to the offline pyttsx3 engine.
3.  Generate a peaceful piano/pad instrumental from scratch with numpy + pydub
    (a gentle, looping chord progression — no external audio files required).
4.  Mix voice over instrumental at roughly an 80/20 balance (voice louder),
    apply a gentle fade-in at the start and a fade-out at the end.
5.  Export the final mix as an MP3.

All dependencies: gTTS, pyttsx3, pydub, numpy (see requirements.txt).
pydub additionally requires the ``ffmpeg`` binary to be available on PATH.
"""

import os
import sys
import tempfile

import numpy as np
from pydub import AudioSegment
from pydub.generators import WhiteNoise

# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #
OUTPUT_FILE = "psalm20_voiceover.mp3"
SAMPLE_RATE = 44100

# Pause lengths (milliseconds)
PAUSE_AFTER_INTRO = 1400
PAUSE_BETWEEN_VERSES = 900
PAUSE_BEFORE_CLOSING = 1600

# Mix levels — voice noticeably louder than the instrumental (~80/20 feel).
# The instrumental is attenuated by this many dB relative to the voice.
INSTRUMENTAL_GAIN_DB = -13.0

# Fades (milliseconds)
FADE_IN_MS = 3500
FADE_OUT_MS = 5000

# Lead-in / tail of instrumental-only ambience around the narration (ms)
LEAD_IN_MS = 3000
TAIL_MS = 5000


# --------------------------------------------------------------------------- #
# The devotional script
# --------------------------------------------------------------------------- #
INTRO = (
    "Welcome, and may peace rest upon you in this moment. "
    "Wherever you are, breathe slowly, quiet your heart, and let the world grow still. "
    "Today we open the Word of God to the twentieth Psalm, "
    "a prayer of blessing and of trust, written for the day of trouble. "
    "Receive it gently, as a word spoken over your own life."
)

# Psalm 20, King James Version — 9 verses.
VERSES = [
    "The LORD hear thee in the day of trouble; "
    "the name of the God of Jacob defend thee.",

    "Send thee help from the sanctuary, "
    "and strengthen thee out of Zion.",

    "Remember all thy offerings, "
    "and accept thy burnt sacrifice. Selah.",

    "Grant thee according to thine own heart, "
    "and fulfil all thy counsel.",

    "We will rejoice in thy salvation, "
    "and in the name of our God we will set up our banners: "
    "the LORD fulfil all thy petitions.",

    "Now know I that the LORD saveth his anointed; "
    "he will hear him from his holy heaven "
    "with the saving strength of his right hand.",

    "Some trust in chariots, and some in horses: "
    "but we will remember the name of the LORD our God.",

    "They are brought down and fallen: "
    "but we are risen, and stand upright.",

    "Save, LORD: let the king hear us when we call.",
]

CLOSING = (
    "Let us pray. "
    "Heavenly Father, in the day of our trouble, hear us. "
    "Defend us by Your great name, send us help from Your holy place, "
    "and strengthen us when we are weak. "
    "We will not trust in chariots, nor in horses, "
    "nor in the fleeting powers of this world, "
    "but we will remember Your name, O LORD our God. "
    "Fulfil the desires You have planted in our hearts, "
    "and let us rise and stand upright in You. "
    "Go now in peace. May the LORD bless you and keep you; "
    "may His face shine upon you, and give you peace, "
    "this day and forevermore. "
    "Amen."
)


# --------------------------------------------------------------------------- #
# Text-to-speech
# --------------------------------------------------------------------------- #
def _synthesize_gtts(text, path):
    """Synthesize ``text`` to an mp3 at ``path`` using gTTS. Raises on failure."""
    from gtts import gTTS

    # slow=False keeps a natural, warm devotional pace.
    gTTS(text=text, lang="en", slow=False).save(path)
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise RuntimeError("gTTS produced an empty file")


def _synthesize_pyttsx3(text, path):
    """Synthesize ``text`` to a wav at ``path`` using the offline pyttsx3 engine."""
    import pyttsx3

    engine = pyttsx3.init()
    engine.setProperty("rate", 150)   # calm, measured pace
    engine.setProperty("volume", 1.0)
    engine.save_to_file(text, path)
    engine.runAndWait()
    engine.stop()
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        raise RuntimeError("pyttsx3 produced an empty file")


def speak(text, tmpdir, idx):
    """
    Render a chunk of narration to an AudioSegment.

    Tries gTTS first (nicer voice, needs network); falls back to the fully
    offline pyttsx3 engine if gTTS is unavailable.
    """
    global _TTS_ENGINE

    # Once we've discovered gTTS is unreachable, don't keep retrying it.
    if _TTS_ENGINE != "pyttsx3":
        mp3_path = os.path.join(tmpdir, f"chunk_{idx}.mp3")
        try:
            _synthesize_gtts(text, mp3_path)
            _TTS_ENGINE = "gtts"
            return AudioSegment.from_mp3(mp3_path)
        except Exception as exc:  # network/API/any failure -> fall back
            if _TTS_ENGINE is None:
                print(f"  gTTS unavailable ({exc.__class__.__name__}); "
                      f"falling back to offline pyttsx3 voice.")
            _TTS_ENGINE = "pyttsx3"

    wav_path = os.path.join(tmpdir, f"chunk_{idx}.wav")
    _synthesize_pyttsx3(text, wav_path)
    return AudioSegment.from_wav(wav_path)


_TTS_ENGINE = None  # None -> unknown, "gtts", or "pyttsx3"


# --------------------------------------------------------------------------- #
# Instrumental generation (numpy + pydub) — soft piano/pad, no external files
# --------------------------------------------------------------------------- #
def _note_to_freq(semitones_from_a4):
    """Equal-tempered frequency, ``semitones_from_a4`` semitones above A4 (440 Hz)."""
    return 440.0 * (2.0 ** (semitones_from_a4 / 12.0))


def _pad_chord(freqs, duration_ms, sample_rate=SAMPLE_RATE):
    """
    Render a warm, sustained pad chord as a float32 numpy array in [-1, 1].

    Each note is built from a fundamental plus a soft octave and fifth, with a
    slightly detuned twin for a gentle chorus/warmth, then shaped by a smooth
    attack/release envelope so chords swell in and out like a prayer-room pad.
    """
    n = int(sample_rate * duration_ms / 1000.0)
    t = np.linspace(0, duration_ms / 1000.0, n, endpoint=False)
    chord = np.zeros(n, dtype=np.float64)

    for f in freqs:
        # Partials: fundamental (strong), octave (soft), fifth (very soft).
        voice = (
            1.00 * np.sin(2 * np.pi * f * t)
            + 0.32 * np.sin(2 * np.pi * (f * 2.0) * t)
            + 0.16 * np.sin(2 * np.pi * (f * 1.5) * t)
        )
        # Detuned twin for warmth (chorus effect).
        detune = (
            1.00 * np.sin(2 * np.pi * (f * 1.003) * t)
            + 0.32 * np.sin(2 * np.pi * (f * 2.006) * t)
        )
        chord += voice + 0.5 * detune

    # Smooth raised-cosine attack/release envelope (soft swell).
    env = np.ones(n)
    ramp = int(sample_rate * 0.9)  # 0.9 s in / out
    ramp = min(ramp, n // 2)
    if ramp > 0:
        rise = 0.5 * (1 - np.cos(np.linspace(0, np.pi, ramp)))
        env[:ramp] = rise
        env[-ramp:] = rise[::-1]

    chord *= env

    # Gentle low-frequency tremolo for a "breathing" pad.
    chord *= 0.92 + 0.08 * np.sin(2 * np.pi * 0.12 * t)

    # Normalise this chord to a safe headroom level.
    peak = np.max(np.abs(chord)) or 1.0
    chord = chord / peak * 0.5
    return chord.astype(np.float32)


def _piano_note(freq, duration_ms, sample_rate=SAMPLE_RATE):
    """
    Render a soft, piano-like note (fast attack, exponential decay) as float32.

    Used sparingly to lay a gentle melodic shimmer over the pad.
    """
    n = int(sample_rate * duration_ms / 1000.0)
    t = np.linspace(0, duration_ms / 1000.0, n, endpoint=False)
    tone = (
        1.00 * np.sin(2 * np.pi * freq * t)
        + 0.45 * np.sin(2 * np.pi * (freq * 2.0) * t)
        + 0.18 * np.sin(2 * np.pi * (freq * 3.0) * t)
    )
    # Piano-ish envelope: near-instant attack, smooth exponential decay.
    attack = int(sample_rate * 0.01)
    env = np.exp(-3.0 * t)
    if attack > 0:
        env[:attack] *= np.linspace(0, 1, attack)
    tone *= env
    peak = np.max(np.abs(tone)) or 1.0
    tone = tone / peak * 0.4
    return tone.astype(np.float32)


def _float_to_segment(samples, sample_rate=SAMPLE_RATE):
    """Convert a float32 [-1, 1] mono array into a 16-bit pydub AudioSegment."""
    samples = np.clip(samples, -1.0, 1.0)
    int16 = (samples * 32767.0).astype(np.int16)
    return AudioSegment(
        int16.tobytes(),
        frame_rate=sample_rate,
        sample_width=2,
        channels=1,
    )


def build_instrumental(total_ms):
    """
    Build a peaceful, prayer-like instrumental at least ``total_ms`` long.

    A slow I–vi–IV–V progression in the key of C is rendered as sustained pad
    chords, with a sparse piano shimmer floating on top, then looped/trimmed to
    fit the narration and softened with a touch of airy noise for ambience.
    """
    # Chord roots (semitones from A4) for a calm I–vi–IV–V in C major,
    # voiced low for warmth.
    #   C3, A2, F2, G2  -> build triads above each root.
    progressions = [
        [-21, -14, -9],   # C major  (C3  E3  G3)
        [-24, -17, -12],  # A minor  (A2  C3  E3)
        [-28, -21, -16],  # F major  (F2  A2  C3)
        [-26, -19, -14],  # G major  (G2  B2  D3)
    ]
    chord_ms = 6000  # each chord swells over six seconds

    pad = np.zeros(0, dtype=np.float32)
    melody_notes = [3, 7, 10, 12, 10, 7]  # gentle motif (semitones from A4-ish)
    mi = 0
    while len(pad) < int(SAMPLE_RATE * (total_ms / 1000.0)):
        for chord in progressions:
            freqs = [_note_to_freq(s) for s in chord]
            block = _pad_chord(freqs, chord_ms)

            # Float a soft piano note in the upper register over each chord.
            note_freq = _note_to_freq(melody_notes[mi % len(melody_notes)])
            shimmer = _piano_note(note_freq, chord_ms)
            # Mix shimmer in quietly, padded to block length.
            m = min(len(block), len(shimmer))
            block[:m] = block[:m] + 0.35 * shimmer[:m]

            pad = np.concatenate([pad, block])
            mi += 1
            if len(pad) >= int(SAMPLE_RATE * (total_ms / 1000.0)):
                break

    instrumental = _float_to_segment(pad)

    # A whisper of pink-ish noise for "air" / room ambience, very low.
    air = WhiteNoise().to_audio_segment(duration=len(instrumental)).apply_gain(-42)
    instrumental = instrumental.overlay(air)

    # Trim to required length and make it stereo to match the voice mix.
    instrumental = instrumental[:total_ms].set_channels(2)
    return instrumental


# --------------------------------------------------------------------------- #
# Assemble the narration
# --------------------------------------------------------------------------- #
def build_narration(tmpdir):
    """Render the full devotional narration with natural pauses between parts."""
    print("Synthesising narration...")
    narration = AudioSegment.silent(duration=0)
    idx = 0

    print("  - intro")
    narration += speak(INTRO, tmpdir, idx)
    idx += 1
    narration += AudioSegment.silent(duration=PAUSE_AFTER_INTRO)

    for vnum, verse in enumerate(VERSES, start=1):
        print(f"  - verse {vnum}")
        narration += speak(verse, tmpdir, idx)
        idx += 1
        narration += AudioSegment.silent(duration=PAUSE_BETWEEN_VERSES)

    narration += AudioSegment.silent(duration=PAUSE_BEFORE_CLOSING)

    print("  - closing prayer / benediction")
    narration += speak(CLOSING, tmpdir, idx)
    idx += 1

    return narration.set_channels(2)


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    with tempfile.TemporaryDirectory() as tmpdir:
        narration = build_narration(tmpdir)

        # Normalise narration to a consistent reference level.
        narration = narration.apply_gain(-narration.max_dBFS - 1.0)

        # Instrumental spans a lead-in, the narration, and a gentle tail.
        total_ms = LEAD_IN_MS + len(narration) + TAIL_MS
        print(f"Building soft prayer-like instrumental ({total_ms/1000:.0f}s)...")
        instrumental = build_instrumental(total_ms)

        # Voice louder than instrumental (~80/20 feel).
        instrumental = instrumental.apply_gain(INSTRUMENTAL_GAIN_DB)

        print("Mixing voice over instrumental (80/20)...")
        mix = instrumental.overlay(narration, position=LEAD_IN_MS)

        print("Applying fade-in and fade-out...")
        mix = mix.fade_in(FADE_IN_MS).fade_out(FADE_OUT_MS)

        # Final safety headroom against clipping.
        if mix.max_dBFS > -0.5:
            mix = mix.apply_gain(-0.5 - mix.max_dBFS)

        print(f"Exporting -> {OUTPUT_FILE}")
        mix.export(
            OUTPUT_FILE,
            format="mp3",
            bitrate="192k",
            tags={
                "title": "Psalm 20 — Devotional Voiceover (KJV)",
                "artist": "Bible Verses Devotional",
                "album": "Psalms",
                "genre": "Spoken Word / Devotional",
            },
        )

    size_kb = os.path.getsize(OUTPUT_FILE) / 1024.0
    print(f"\nDone. Wrote {OUTPUT_FILE} "
          f"({size_kb:.0f} KB, {len(mix)/1000:.0f}s) using the "
          f"'{_TTS_ENGINE}' voice engine.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise
