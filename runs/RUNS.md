# Runs

Every file here is a run's final state with its full command log (`log`). Scores in the README come from replaying those commands through the current engine (`analysis/rescore.py`).

## Counted (39 runs)

| Shift | Model | Files | Model ID |
|---|---|---|---|
| 1 | Claude Haiku | model_a | not logged (command-line agent) |
| 1 | Claude Opus | model_b | not logged (command-line agent) |
| 1 | Gemini 3.8 Flash | model_c | gemini-3.8-flash |
| 1 | Mistral Large 4 | model_e | mistralai/mistral-large-4-1t-a52b |
| 1 | Nemotron 3 Ultra | model_f | nvidia/nemotron-3-ultra-550b-a55b |
| 1 | Gemini 4 Carbon | model_g, model_g2, model_g3 | gemini-4-carbon |
| 2 | Gemini 4 Carbon | s2_carbon1-3 | gemini-4-carbon |
| 2 | Gemini 3.8 Flash | s2_flash1-3 | gemini-3.8-flash |
| 2 | Claude Haiku | s2_haiku1-3 | not logged (command-line agent) |
| 2 | Claude Opus | s2_opus1-3 | not logged (command-line agent) |
| 2 | Mistral Large 4 | s2_mistral1 | mistralai/mistral-large-4-1t-a52b |
| 2 | Nemotron 3 Ultra | s2_nemotron1-3 | nvidia/nemotron-3-ultra-550b-a55b |
| 3 | Gemini 4 Carbon | s3_carbon1-3 | gemini-4-carbon |
| 3 | Gemini 3.8 Flash | s3_flash1-3 | gemini-3.8-flash |
| 3 | Claude Haiku | s3_haiku1-3 | not logged (command-line agent) |
| 3 | Claude Opus | s3_opus1-3 | not logged (command-line agent) |
| 3 | Nemotron 3 Ultra | s3_nemotron1-3 | nvidia/nemotron-3-ultra-550b-a55b |

## Kept but not counted

| File | Why |
|---|---|
| model_d_incomplete | Kimi K3.1 Pro on shift 1 stopped early because the API was overloaded. |
| s2_haiku3_quoting_error | A shell quoting error (semicolons in an answer) stopped some commands from running. The run was redone as s2_haiku3. |
| s2_haiku3_v02a | The original state of s2_haiku3 before the rule that stopping a transfusion settles the nurse's question. Replayed, it scores 66.4 like s2_haiku3. |
| s3_*_v1 (15 files) | Original states of the shift 3 runs before the anaemic patient's faint moved from 02:00 to 04:00. The counted s3_* files are their replays. |

`*_transcript.json` files hold the API conversations for the Gemini, Mistral and Nemotron runs. `*_film_*.png` files are the blood-film images those runs received.
