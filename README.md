# Psalm 20 — Devotional Voiceover

Generates a complete devotional voiceover of **Psalm 20 (KJV)** mixed with a
soft, prayer-like instrumental, exported as `psalm20_voiceover.mp3`.

The finished audio contains:

- A **warm devotional intro** before verse 1
- All **nine verses** of Psalm 20 (KJV) with **natural pauses** between them
- A **closing prayer / benediction** after the final verse
- A self-generated **soft piano/pad instrumental** underneath the voice
- An **80/20 voice-louder mix** with a gentle **fade-in** and **fade-out**

> **Note on verse count:** Psalm 20 in the King James Version has **9 verses**
> (not 11). The benediction therefore follows verse 9, which is the last verse
> of the psalm.

## Files

| File | Purpose |
|------|---------|
| `generate_psalm20.py` | The generator: TTS narration + instrumental + mix + export |
| `psalm20_script.txt` | Human-readable voiceover script (intro, verses, benediction) |
| `requirements.txt` | Python dependencies |
| `psalm20_voiceover.mp3` | The exported final audio (2-minute devotional) |

## Requirements

- **Python 3.8+**
- The **`ffmpeg`** binary on your `PATH` (pydub needs it to read/write MP3)
- Python packages from `requirements.txt`

Install everything:

```bash
# System dependency (Debian/Ubuntu)
sudo apt-get install -y ffmpeg espeak-ng   # espeak-ng powers the offline voice

# Python dependencies
pip install -r requirements.txt
```

## Usage

```bash
python generate_psalm20.py
```

This writes `psalm20_voiceover.mp3` to the current directory.

## How the audio is built

1. **Narration** — Each section (intro, each verse, closing prayer) is rendered
   to speech. The script tries **gTTS** (Google Text-to-Speech) first for a
   natural voice; if the network/API is unavailable it **automatically falls
   back to the offline `pyttsx3` engine** (espeak-ng), so it always produces
   audio. Silence segments are inserted between parts for natural pauses.
2. **Instrumental** — A peaceful, looping **I–vi–IV–V** chord progression in C
   is synthesised from scratch with **numpy + pydub** as warm, swelling pad
   chords, with a sparse soft-piano shimmer and a whisper of room "air." No
   external audio files are required.
3. **Mix** — The narration is overlaid on the instrumental with the
   instrumental attenuated (~`-13 dB`) so the **voice sits clearly on top
   (≈80/20)**.
4. **Polish** — A **3.5 s fade-in** and **5 s fade-out** are applied, the mix
   is kept below 0 dBFS to avoid clipping, and it is exported as a 192 kbps MP3
   with ID3 tags.

## Tuning

Open `generate_psalm20.py` and adjust the constants near the top:

- `PAUSE_BETWEEN_VERSES`, `PAUSE_AFTER_INTRO`, `PAUSE_BEFORE_CLOSING` — pacing
- `INSTRUMENTAL_GAIN_DB` — voice/music balance (more negative = quieter music)
- `FADE_IN_MS`, `FADE_OUT_MS` — fade lengths
- `LEAD_IN_MS`, `TAIL_MS` — instrumental-only ambience before/after the words
