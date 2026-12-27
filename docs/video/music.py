"""The music of the demo: recorded harp, double bass and nylon guitar over a quiet synthesised
techno beat.

python3 music.py events.json music.wav HARP_FOLDER BASS_FOLDER GUITAR_FOLDER

The recordings are the tonejs-instruments samples (CC BY 3.0), see README.md here.
"""
import json
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

RATE, LENGTH, BEAT = 44100, 60.0, 0.5
rng = np.random.default_rng(7)


def time(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def load(folder):
    """The samples of an instrument by MIDI number: A4.mp3 is 69, As4.mp3 is A sharp."""
    steps = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    found = {}
    for file in Path(folder).glob("*.mp3"):
        letter, sharp, octave = re.fullmatch(r"([A-G])(s?)(\d)", file.stem).groups()
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(file), "-f", "f32le",
                              "-ac", "1", "-ar", str(RATE), "-"], capture_output=True, check=True).stdout
        sound = np.frombuffer(raw, "<f4").astype(float)
        start = np.argmax(np.abs(sound) > 0.02 * np.abs(sound).max())
        found[12 * (int(octave) + 1) + steps[letter] + len(sharp)] = sound[start:] / np.abs(sound).max()
    return found


def play(samples, note, seconds):
    """The nearest recording, played faster or slower to the note."""
    near = min(samples, key=lambda n: abs(n - note))
    sound, speed = samples[near], 2 ** ((note - near) / 12)
    at = np.arange(0, min(len(sound) - 1, seconds * RATE * speed), speed)
    out = np.interp(at, np.arange(len(sound)), sound)
    release = min(len(out), int(0.25 * RATE))
    out[-release:] *= np.linspace(1, 0, release)
    return out


def lowpass(sound, cutoff):
    spectrum = np.fft.rfft(sound)
    freq = np.fft.rfftfreq(len(sound), 1 / RATE)
    return np.fft.irfft(spectrum / (1 + (freq / cutoff) ** 4), len(sound))


def add(track, at, sound, volume, pan=0.0):
    i = int(at * RATE)
    sound = sound[: max(0, track.shape[1] - i)]
    track[0, i : i + len(sound)] += volume * (1 - pan) * sound
    track[1, i : i + len(sound)] += volume * (1 + pan) * sound


harp, bass, guitar = (load(folder) for folder in sys.argv[3:6])
size = int(RATE * LENGTH)
song, pad = np.zeros((2, size)), np.zeros((2, size))


def kick():
    t = time(0.3)
    return np.sin(2 * np.pi * (46 * t + 1.6 * (1 - np.exp(-t * 34)))) * np.exp(-t * 13) * np.minimum(1, t * 300)


def hat(seconds, decay):
    t = time(seconds)
    noise = np.diff(rng.standard_normal(len(t) + 1))
    return lowpass(noise, 9000) * np.exp(-t * decay)


def saw(note, seconds):
    """A warm, slightly detuned synth voice."""
    t = time(seconds)
    out = sum(2 * ((hz(note) * d * t) % 1) - 1 for d in (0.996, 1.0, 1.005))
    return lowpass(out, 900) * np.minimum(1, t * 3) * np.minimum(1, (seconds - t) * 3)


# the same melody as before, an octave lower: C, Am, F, G, two seconds each
CHORDS = [(36, [60, 64, 67]), (33, [57, 60, 64]), (29, [57, 60, 65]), (31, [59, 62, 67])]
PATTERN = [0, 1, 2, 1, 0, 2, 1, 2]
for bar in range(int(LENGTH / 2)):
    root, notes = CHORDS[bar % 4]
    start = bar * 2
    for i, n in enumerate(PATTERN):
        if start < 4 and i % 2:
            continue
        add(song, start + i * BEAT / 2 + rng.uniform(0, 0.008), play(harp, notes[n], 1.4),
            rng.uniform(0.2, 0.25), -0.2)
    for note in notes:
        add(pad, start, saw(note - 12, 2.0), 0.018, (note - 62) / 12)
    if start >= 4:
        add(song, start, play(bass, root, 1.0), 0.3)
        add(song, start + 3 * BEAT, play(bass, root + 7, 0.6), 0.18)
        if 12 <= start < 56:
            add(song, start + BEAT, play(guitar, notes[2], 0.9), 0.09, 0.4)
            add(song, start + 3.5 * BEAT, play(guitar, notes[1], 0.7), 0.07, 0.4)
        for i in range(4):
            if start < 56:
                add(song, start + i * BEAT, kick(), 0.28)
                add(song, start + i * BEAT + BEAT / 2, hat(0.09, 55), 0.02, 0.3)
for note in (48, 55, 60, 64, 67, 72):
    add(song, 58 + (note - 48) * 0.004, play(harp, note, 2.0), 0.18)

# the pad ducks under the kick
duck = np.ones(size)
for at in np.arange(4, 56, BEAT):
    i = int(at * RATE)
    n = min(size - i, int(0.35 * RATE))
    duck[i : i + n] = 0.35 + 0.65 * np.linspace(0, 1, n) ** 0.6
song += pad * duck

events = json.load(open(sys.argv[1]))
for at in events["level"]:  # a soft breath of filtered noise as the border passes
    t = time(0.55)
    add(song, max(0, at - 0.1), lowpass(rng.standard_normal(len(t)), 1800) * np.sin(np.pi * t / 0.55) ** 2, 0.05)
for at in events["pop"] + events["click"]:  # a quiet wooden tick
    t = time(0.06)
    add(song, at, np.sin(2 * np.pi * 420 * t) * np.exp(-t * 110) + 0.3 * hat(0.06, 160), 0.1)
for start, end in events["type"]:
    for at in np.arange(start, end, 0.085):
        add(song, at + rng.uniform(0, 0.025), lowpass(rng.standard_normal(500), 3000) * np.exp(-np.arange(500) / 80), 0.025)

fade = np.linspace(1, 0, int(1.5 * RATE))
song[:, -len(fade):] *= fade
song *= 0.82 / np.abs(song).max()
with wave.open(sys.argv[2], "wb") as out:
    out.setnchannels(2)
    out.setsampwidth(2)
    out.setframerate(RATE)
    out.writeframes((song.T * 32767).astype("<i2").tobytes())
