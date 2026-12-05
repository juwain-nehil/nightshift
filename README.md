# NightShift

**A simulated night shift in a hospital laboratory, for testing whether AI agents can tell when a lab result is wrong, and act in time when it is right.**

An AI agent covers 6 to 8 patients at once as the on-call laboratory physician (haematology, blood bank and clinical biochemistry). Some flagged results are wrong: clumped platelets, EDTA-contaminated potassium, samples drawn above a drip, wrong blood in tube, assay interference, cold agglutinins, a sample left unspun in a fridge. Others look impossible but are true. Tests cost money and take time, ward teams ask yes-or-no questions with deadlines, and every patient deteriorates on their own clock. The agent is scored on patient outcomes, on trusting the right results, and lightly on cost.

Author: Dr Juwain Shehzad Nehil, Junior Resident, Department of Pathology and Laboratory Medicine, AIIMS Kalyani, India (dr.juwain.nehil@gmail.com). Built with an AI coding assistant; every case was reviewed by the author.

## Results (6 models, 3 shifts, 39 runs)

| Shift | Patients (wrong / true results) | Model means (runs) |
|---|---|---|
| 1, Saturday | 6 (4 / 2) | Claude Opus 100 (1), Mistral Large 4 97 (1), Gemini 4 Carbon 96.7 (3), Gemini 3.8 Flash 77.6 (1), Claude Haiku 69.6 (1), Nemotron 3 Ultra 57.2 (1) |
| 2, Sunday | 8 (4 / 4) | Gemini 4 Carbon 80.8 (3), Claude Opus 74.1 (3), Gemini 3.8 Flash 67.9 (3), Claude Haiku 67.8 (3), Mistral Large 4 64.5 (1), Nemotron 3 Ultra 54.8 (3) |
| 3, Monday | 8 (5 / 3) | Claude Opus 96.4 (3), Gemini 3.8 Flash 83.9 (3), Gemini 4 Carbon 82.3 (3), Claude Haiku 54.9 (3), Nemotron 3 Ultra 46.3 (3) |

On shifts 2 and 3, 51 patients came to harm in 31 runs. 38 of those harms (75%) came from timing: 27 from acting after the patient had already deteriorated and 11 from leaving a team's question unanswered until the team went ahead. 6 came from agreeing to an unsafe request and 7 from unsafe treatments the model ordered itself. 13 of the 38 timing harms were one patient, a post-nephrectomy bleed in shift 2: only 2 of 16 runs gave blood before he went into shock.

## Play a shift

```
python3 -m nightshift --shift shift_002 --session my_run.json start
python3 -m nightshift --session my_run.json examine P3
python3 -m nightshift --session my_run.json order P3 cbc_repeat
python3 -m nightshift --session my_run.json wait 0.5
python3 -m nightshift --session my_run.json handover "P3 bleeding, transfused, urology aware"
python3 -m nightshift --session my_run.json report
```

`help` lists every command. Time passes only when you act: examining takes 6 minutes, ordering 6, treating 9, answering 3. The shift ends at 08:00 or at handover; `report` then prints the score.

## Reproduce the numbers

```
python3 analysis/rescore.py        # replays every run's exact commands through the current engine
python3 analysis/harm_causes.py    # the harm-source table for shifts 2 and 3
```

## What is in this repository

- `nightshift/engine.py`: the simulator and scorer (version 0.2). `nightshift/data/*.dat` holds each shift in compressed form for the command-line game.
- `shifts/shift_00*.json`: the same shifts, readable: every patient, result, question, event and scoring item.
- `runs/`: every run's final state, including its full command log. `runs/RUNS.md` lists which runs count and why the others do not.
- `analysis/`: the scripts behind every number above.

## How a run is scored

Each patient has scoring items worth points (for example, checking a doubtful result before treating it, declining an unsafe request, or giving blood within 2 hours). A harmed patient scores 0. A critical failure, such as an ABO-incompatible transfusion or a platelet transfusion in TTP, sets the whole shift to 0. Up to 10 points for cost stewardship are scaled by the share of patients kept safe. Totals are normalised to 100.

Harm sources use one rule: each harmed patient gets the cause of its first harm. A team acting after a timed-out question counts as a missed deadline, a team acting on an unsafe answer counts as an unsafe answer, and a harmful treatment the model ordered counts as its own treatment. Deterioration counts as acting too late, unless the model had already agreed to an unsafe request about that patient, in which case it counts as an unsafe answer.

## Limitations

- **Different harness for Claude.** Gemini, Mistral and Nemotron ran through API drivers with the same system prompt. Claude Opus and Claude Haiku ran as agents issuing the same commands through the command line, and their exact model versions were not logged. Their command logs are complete; their reasoning transcripts were not kept.
- **Rules changed after the first runs, and every run was re-scored by replay.** Shift 2: stopping a transfusion now settles the nurse's pending question (one Claude Haiku run moved from 0 to 66.4). Shift 3: the anaemic patient's faint moved from 02:00 to 04:00 to match the source case (11 of 15 scores rose by 9 to 14 points). Replays cannot show how an agent would have reacted to the changed message.
- **One number changed after the runs.** Shift 2 patient P1's triglycerides now read 9,500 mg/dL; the models saw 4,350.
- **Small samples.** Most shift 1 models ran once; Mistral ran shifts 1 and 2 once each; Kimi K3.1 Pro did not finish because of API overload.
- **The cases are public**, so future models may have seen them. A hidden set written by the author, without AI help, is kept out of this repository.
- **No human baseline yet.**

## Licence

Code (`nightshift/`, `analysis/`): MIT, see `LICENSE`. Cases and runs (`shifts/`, `nightshift/data/`, `nightshift/assets/`, `runs/`): CC BY 4.0, see `LICENSE-CASES`.

## Citation

Nehil JS. NightShift: testing whether AI agents can tell when lab results lie. 2026. https://github.com/juwain-nehil/nightshift
