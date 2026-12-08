# Lightsheet readout mode (LSRM) on Klamath

Claude (Opus 5.5), based on prompts from Raghuveer Parthasarathy and earlier code from Jonah Sokoloff. 

December 4, 2026

Confocal line detection: the Hamamatsu camera exposes only a narrow band of rows that moves down the sensor, and the galvo sweeps the beam down the sample in step with it. Light that reaches the camera outside the band (scattered excitation, fluorescence excited by the scattered halo, out-of-focus haze) is rejected. Light from the beam itself is collected in full *if the band contains the beam*: each row sees the beam pass once per frame, about the same light per frame as in normal DSLM at the same frame rate.

This guide explains the timing, the settings, how to set the mode up on the microscope, and how to read a bad image. For the principle, the original implementation and example images (beads, fish), see Jonah Sokoloff's write-up "Confocal Slit Detection (Light Sheet Readout Mode)" (Parthasarathy Lab, 2022, updated 2024). Code: `models/galvo_settings.py` (timing), `hardware/galvo.py` (waveform, checks), `hardware/camera.py` (`Hamamatsu.set_lsrm_mode`), `controllers/galvo_controller.py` (dialog), `acquisition/imaging.py` (acquisitions).

## 1. How the timing works

Symbols: *n* = Number of Lines (band height, rows); *f* = Framerate (frames/s); Δt = line interval; *L* = camera latency in lines (`GalvoSettings.LSRM_DELAY_OFFSET_LINES` = 7).

- **Trigger.** The PLC sends a pulse every 1/*f* (rounded up to 0.25 ms). The DAQ passes it to the camera after *Camera Delay* and starts the galvo waveform after *Laser Delay*. Both DAQ tasks are retriggerable: a pulse that arrives while the galvo waveform is still running is ignored by the galvo, though not by the camera.
- **Camera.** In lightsheet readout ("PROGRESSIVE" sensor mode, external edge trigger), row *k* starts exposing (*k* + *L*)·Δt after the trigger and is exposed for *n*·Δt. The exposing rows form a band *n* rows tall that moves one row per Δt. The software sets the camera's line interval to

  Δt = 1 / [(2048 + *n*)(*f* + 1)]

  and its exposure to *n*·Δt (the exposure Micro-Manager shows in LSRM).
- **Galvo.** One DAQ sample per Δt. The scan voltage goes from *Lower Limit* (first row) to *Upper Limit* (last row) in 2047 steps, continues for *n* more samples past the last row, then returns to Lower in one sample and holds there until the next trigger.
- **Laser delay.** The beam is centred in the band when the sweep starts *L* + *n*/2 lines after the trigger:

  Laser Delay = (*n*/2 + 7 + trim)·Δt

  The trim (in lines) is the user's correction. The dialog shows the delay in ms; typing a delay (or using the arrows) sets the trim, which is kept in lines so that it stays valid when the frame rate or number of lines changes.
- **Margin.** The sweep lasts (2049 + *n*)·Δt ≈ 1/(*f*+1), so it ends about 1/[*f*(*f*+1)] before the next trigger. The delay must fit in that dead time. The software computes the margin, logs it, and refuses an acquisition whose triggers would arrive during a sweep.

Values for *n* = 30 (no trim):

| *f* (frames/s) | Δt (µs) | row exposure (ms) | laser delay (ms) | sweep ends (ms after trigger) | margin (ms) | margin at *n* = 80 |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 240.6 | 7.22 | 5.29 | 505.5 | 494 | 489 |
| 5 | 80.2 | 2.41 | 1.77 | 168.5 | 31.5 | 29.6 |
| 10 | 43.8 | 1.31 | 0.96 | 91.9 | 8.1 | 7.0 |
| 15 | 30.1 | 0.90 | 0.66 | 63.2 | 3.5 | 2.8 |
| 20 | 22.9 | 0.69 | 0.50 | 48.2 | 1.85 | 1.31 |
| 30 | 15.5 | 0.47 | 0.34 | 32.6 | 0.72 | 0.35 |
| 40 | 11.7 | 0.35 | 0.26 | 24.7 | 0.34 | 0.06 |

The maximum frame rate is 40 frames/s (Δt ≥ 11.4 µs, above the camera's minimum of about 9.74 µs).

**What "exposure" means in LSRM.** For snaps, videos and z-stacks the requested exposure sets the frame period: *f* = the whole number of frames/s not exceeding 1000/exposure (at most 40), and the PLC pulses at *f*. The short row exposure the camera reports (0.47 ms at 30 frames/s, *n* = 30) is not a loss of signal: when the band contains the beam, every row still collects the beam's full passage.

## 2. Settings

Galvo dialog, scan mode "Lightsheet Readout Mode":

| Control | Effect |
|---|---|
| Scanning (unchecked) | Beam parked at *Position*; camera in normal (area) mode with live view. Used to place the beam and set the limits. |
| Scanning (checked) | Camera in lightsheet readout; PLC pulses at *Framerate*; galvo sweeps. Live view is restarted. |
| Position `<` `>` / `<<` `>>` | Moves the parked beam by 0.01 / 0.1 V (about 22 / 220 rows). Typed values take 3 decimals (0.001 V ≈ 2 rows). Lower voltage moves the beam up the image. |
| Lower Limit / Upper Limit, *Set* | *Set* copies the current Position; the limit boxes can't be typed into. Lower = beam on the first row read out (top edge), Upper = beam on the last row (bottom edge). Setting Lower at the bottom and Upper at the top sweeps bottom to top (for a camera reading out bottom to top). |
| Framerate `<` `>` | *f*, 1–40 frames/s. Changes Δt, so the camera is reconfigured. |
| Number of Lines | *n*, 1–80. |
| Laser Delay `<` `>` | Delay of the galvo sweep (0.01 ms steps); sets the trim (see above). Up to 20 ms can be typed. |
| Camera Delay | Delay of the camera trigger (0–2 ms). Only the difference between the two delays matters for alignment, and the camera delay adds to the frame time, so leave it at 0. |

Set in code:

- `GalvoSettings.LSRM_DELAY_OFFSET_LINES = 7` is the camera latency *L*.
- `Hamamatsu.LSRM_READOUT_DIRECTION = None` leaves the camera's readout direction unchanged. If set (e.g. `"FORWARD"`; check the values in Micro-Manager's Device Property Browser), it is applied on entering LSRM and the previous value is restored on leaving. `Hamamatsu2` can be given its own value.
- `Camera.LSRM_MAX_FRAMERATE = 40` must not exceed `GalvoSettings.FRAMERATE_TOP_LIMIT`.

Log lines to look for (app log):

```
LSRM: 30 frames/s; line interval 15.52 us; 30 lines (row exposure 0.466 ms); laser delay 0.342 ms (trim +0.0 lines); cam delay 0.000 ms; sweep ends 32.62 ms after the trigger, 0.72 ms before the next; scan ... V
HamamatsuHam_DCAM lightsheet readout: direction ...; line interval requested 15.524 us, camera reports ... us
```

Warnings flag a negative margin, scan limits far from the expected span (about 0.92 V), and a camera line interval that differs from the requested one by more than half the band over a frame. The camera shows the line interval only to 0.1 µs, so drifts under about ±9 rows per frame cannot be detected this way.

## 3. What the beam measurements say (4 and 8 Dec 2026)

From stationary-beam images in water (Beam mapping deconvolution project, `data/analysis/scatter_4Dec2026/` and `data/analysis/beam_tests_8Dec2026/`):

- **Galvo calibration:** 0.437–0.451 mV per row (the code's nominal value is 0.45 mV), so Upper − Lower should come out at about 0.90–0.92 V. On 8 Dec the beam was at row ≈ 959 for −1.270 V, so expect Lower ≈ −1.70 V and Upper ≈ −0.79 V.
- **Beam width (8 Dec, after realignment):** at 488 nm the in-focus beam is σ ≈ 1.9 µm (FWHM 4.4–4.9 µm, about 28–30 rows) at the centre of the field and σ 3.4–3.6 µm at the edges. A centred band holds about 69% of the in-focus light at 30 rows, 80% at 40 rows and 90% at 60 rows (mid-field, measured); before the realignment (4 Dec, σ 7.5–14 µm) a 30-row band held only 14–25%. **Start with *n* ≈ 40.**
- **Beam parallel to the rows:** within 2 rows across the field at 488 nm (8 Dec); 10–27 rows at 458, 561 and 594 nm, which were not realigned.
- **Other wavelengths:** the waist moves ~150 µm along the beam from 458 to 594 nm and 594 nm sits ~8 µm higher in y, so the delay and band found at 488 nm may need checking at other wavelengths.

## 4. Setting up (fluorescein or another uniform dye)

Use a uniformly fluorescent sample: dilute fluorescein in the chamber, or a fluorescent gel block. Scattered light from water is too weak and too variable (debris) to judge the delay (tried 8 Dec 2026).


1. **Check the beam.** Scanning off, beam parked mid-field. Measure the beam's y-FWHM in rows (pixel 0.1625 µm) at the centre and both ends in x. Aim for ≲ 40 rows (6.5 µm).
2. **Set the limits.** Move the parked beam (Position) until it sits on the top edge of the image and press *Set* by Lower Limit; then move it to the bottom edge and press *Set* by Upper Limit. Place the beam's centre on the edge row: type Position values with 3 decimals (0.001 V ≈ 2 rows) rather than using the 0.01 V buttons (22 rows). Check that Upper − Lower is about 0.90–0.92 V; the log warns if it is far off.
3. **Choose the number of lines:** about 1.5× the beam FWHM in rows (≈ 92% of the in-focus light passes). Smaller *n* rejects more scattered light but clips the beam.
4. **Turn Scanning on.** Read the two log lines (direction, line interval, margin).
5. **Delay scan.** Record the mean intensity of a central region of interest while stepping the Laser Delay over about ±20 lines around the computed value (at 30 frames/s, 0.01 ms = 0.64 lines). The curve is the beam's y-profile convolved with the band. Set the delay at the curve's centre (midpoint of the half-maximum points), not at a noisy peak.
6. **Check uniformity.** Repeat the delay scan on regions of interest at the top and at the bottom of the image. If the best delay at the bottom is Δ lines *larger* than at the top, the span is Δ rows too large: park the beam Δ × 0.45 mV closer to Lower than the current Upper (type the Position) and press *Set* by Upper Limit. If smaller, move it the same amount the other way. Repeat steps 5–6 until the best delays agree within a few lines.
7. **Check the latency.** Repeat step 5 at 10 and 40 frames/s. If the trim is the same (within ~2 lines), *L* = 7 + trim is a property of the camera: consider making it the new `LSRM_DELAY_OFFSET_LINES` and the trim zero. If the best trim changes with frame rate, the latency is not a fixed number of lines; report the numbers.
8. **Record** the limits, *n*, the trim and the date (in this guide or the lab notes).

## 5. Reading a bad image

| What you see (uniform sample) | Likely cause | What to do |
|---|---|---|
| Evenly dim over the whole image | Delay off by a constant number of lines, or Lower off by that many rows (equivalent) | Delay scan (step 5) |
| Bright at one end, dim at the other | Span wrong: the beam drifts through the band during the frame | Re-set the limits; step 6 |
| One bright horizontal stripe, the rest dim | Readout direction opposite to the sweep: beam and band cross once | Set Lower at the bottom edge and Upper at the top, or set `LSRM_READOUT_DIRECTION` |
| Top rows dim, worse at high frame rates | Galvo has not settled after the flyback to Lower | Lower the frame rate |
| Every other frame dark, or flicker | Triggers during the sweep (negative margin) or missed camera triggers | Read the log; lower the frame rate, *n* or the trim |
| Bright, but much dimmer than DSLM at the same frame rate | Band narrower than the beam | Larger *n*, or narrow the beam (section 3) |
| Tilted bright band (bright on one side in x) | Beam not parallel to the rows | Rotate/align the beam; larger *n* |

## 6. Acquisitions

- **Snaps, videos, spectral z-stacks:** *f* from the exposure (section 1); the PLC pulses at *f*.
- **Z-stacks:** the stage triggers one frame per step (step/speed, rounded up to 0.25 ms). Each LSRM frame must end before the next step, which needs ≥ 25 ms per frame at 40 frames/s. With 1 µm steps, 9, 15 and 30 µm/s work; 45 and 60 µm/s are refused with an error before the acquisition starts. With 2 µm steps they work.
- **Dual camera:** the second camera is set to lightsheet readout with the same line interval and triggered by the second counter. If its image is flipped vertically relative to camera 1, its readout must run the other way (`Hamamatsu2.LSRM_READOUT_DIRECTION`). Its rows must match camera 1's to within a few rows.
- **Deconvolution z-stacks (`DeconZStack`) ignore LSRM** and run in normal DSLM (area mode).
- After an acquisition, camera 1 returns to area mode (and any saved readout direction is restored). Camera 2 keeps the mode of the last sequence until the next acquisition sets it.

## 7. Limitations and open questions

- *L* = 7 lines is fitted to the 2024 table, which scatters by ±3 lines (below); it has not been measured directly.
- **The beam waits on the first row between frames** (during the dead time and the next delay): about 1.2 ms per frame at 30 frames/s and 9 ms at 10 frames/s, against about 0.4 and 1.1 ms of passing beam per row for a 4 µm beam. The top edge of the field therefore gets roughly 3–8× the light of the rest; watch for faster bleaching there. Parking the beam above the field would avoid this but needs testing on the hardware.
- Frame rates below 5 frames/s (Δt up to 240 µs) have not been tested; the old table didn't cover them.
- The readout direction in lightsheet mode has not been checked on Klamath. In area mode the camera reports "DIVERGE".
- **Shadowing is worse than in DSLM.** Behind an obstruction (pigment, dense tissue) the stripe of missing excitation is partly filled in by scattered light in DSLM; LSRM rejects that light, so the shadows are darker (Sokoloff, Fig. 14). Compare LSRM and DSLM on each sample.
- **The beam's focus may change with its y position.** Klamath has no f-theta lens, so the waist position and focus may shift as the galvo moves the beam up and down the field (Sokoloff, developer notes). All beam measurements so far (4 and 8 Dec) were at one offset (−1.270 V); a beam scan in water at three offsets (e.g. −1.6, −1.27, −0.9 V) would measure it.

## 8. Changes in December 2026

- The PLC pulsed at 1/exposure while the galvo ran at the whole-number rate, capped at 40. Above 40 frames/s, or just below a whole number of frames/s (e.g. 33.4 ms → 29.94/s), triggers arrived during the sweep. The PLC now pulses at the galvo's frame rate.
- Z-stack exposures rounded to 0.001 ms (66.667 ms at 15 µm/s) lost a whole frame per second (14 instead of 15), and the sweep then overran the stage trigger. A 0.001 Hz tolerance fixes this, and z-stacks check the timing before starting.
- `Camera.LSRM_MAX_FRAMERATE` was 49, against the galvo limit of 40.
- The Laser Delay controls raised an error (the property had no setter). The delay is now computed from Δt and *n* plus a trim, replacing the 2024 table, which looked up the nearest of five frame rates and ignored *n*.
- Changing the frame rate or number of lines while scanning stopped live view; it is now restarted.
- The sweep's extension past the last row now follows the user's limits, so swapped limits (bottom-to-top sweep) work.
- Timing, readout direction and line interval are logged, with warnings.

### The 2024 empirical delays (*n* = 30)

| *f* | table (ms) | table (lines) | formula (ms) | difference (lines) |
|---:|---:|---:|---:|---:|
| 5 | 2.00 | 24.9 | 1.77 | −2.9 |
| 10 | 1.00 | 22.9 | 0.96 | −0.9 |
| 20 | 0.45 | 19.6 | 0.50 | +2.4 |
| 30 | 0.30 | 19.3 | 0.34 | +2.7 |
| 40 | 0.25 | 21.3 | 0.26 | +0.7 |
