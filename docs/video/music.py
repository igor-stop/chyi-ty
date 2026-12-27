"""The music of the demo, made from sine waves, so nobody else has rights to it.

python3 music.py events.json music.wav
"""
import json
import sys
import wave

import numpy as np

RATE, LENGTH, BEAT = 44100, 60.0, 0.5
rng = np.random.default_rng(7)
song = np.zeros(int(RATE * LENGTH))


def add(at, sound, volume):
    i = int(at * RATE)
    sound = sound[: max(0, len(song) - i)]
    song[i : i + len(sound)] += volume * sound


def time(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def hz(note):
    return 440 * 2 ** ((note - 69) / 12)


def marimba(note, seconds=0.5):
    t, f = time(seconds), hz(note)
    body = np.sin(2 * np.pi * f * t) * np.exp(-t * 8)
    knock = 0.3 * np.sin(2 * np.pi * f * 3.93 * t) * np.exp(-t * 30)
    return (body + knock) * np.minimum(1, t * 400)


def bass(note):
    t, f = time(0.45), hz(note)
    return (np.sin(2 * np.pi * f * t) + 0.25 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 6) * np.minimum(1, t * 200)


def kick():
    t = time(0.18)
    return np.sin(2 * np.pi * (55 * t + 2.2 * (1 - np.exp(-t * 40)))) * np.exp(-t * 20)


def hiss(seconds, decay):
    t = time(seconds)
    noise = np.diff(rng.standard_normal(len(t) + 1))
    return noise * np.exp(-t * decay)


# C, Am, F, G: two seconds each
CHORDS = [(48, [72, 76, 79]), (45, [69, 72, 76]), (41, [69, 72, 77]), (43, [71, 74, 79])]
PATTERN = [0, 1, 2, 1, 0, 2, 1, 2]
for bar in range(int(LENGTH / 2)):
    root, notes = CHORDS[bar % 4]
    start = bar * 2
    for i, n in enumerate(PATTERN):
        if start < 4 and i % 2:
            continue
        add(start + i * BEAT / 2, marimba(notes[n] + (12 if i == 5 and bar % 2 else 0)), 0.16)
    if start >= 4:
        for i in range(4):
            add(start + i * BEAT, bass(root if i != 2 else root + 7), 0.22)
            if start < 56:
                add(start + i * BEAT, kick(), 0.3 if i % 2 == 0 else 0.12)
                add(start + i * BEAT + BEAT / 2, hiss(0.07, 70), 0.035)
for note in (60, 64, 67, 72, 76):
    add(58, marimba(note, 2.0), 0.14)

events = json.load(open(sys.argv[1]))
for at in events["level"]:
    for i, note in enumerate((79, 84, 88)):
        add(at + i * 0.07, marimba(note, 0.4), 0.12)
for at in events["pop"]:
    t = time(0.09)
    add(at, np.sin(2 * np.pi * (500 * t + 3000 * t * t)) * np.exp(-t * 35), 0.11)
for at in events["click"]:
    add(at, hiss(0.03, 200), 0.25)
for start, end in events["type"]:
    for at in np.arange(start, end, 0.075):
        add(at + rng.uniform(0, 0.02), hiss(0.015, 350), 0.07)

fade = time(1.5) / 1.5
song[-len(fade):] *= fade[::-1]
song = np.tanh(song * 1.3)
song *= 0.85 / np.abs(song).max()
with wave.open(sys.argv[2], "wb") as out:
    out.setnchannels(1)
    out.setsampwidth(2)
    out.setframerate(RATE)
    out.writeframes((song * 32767).astype("<i2").tobytes())
