# Evaluations

## Not measured

There was no API key, so nothing here says how good the assistant is. **Not measured:** the quality of its answers, how often it picks the right skill or tool, how well it understands Hindi and Hinglish, its cost per chat, its speed, and whether a real model resists prompt injection (M-AI-01 as a quality target). The tests use a scripted stand-in. They prove what the code around a model guarantees, whatever the model says.

To measure it once a key is in `.env`:

```bash
make eval-model                      # at most 50 US cents
EVAL_CAP_CENTS=200 make eval-model   # at most 200; more than 500 is refused
```

The cap is enforced in code: the largest possible price of a call is set aside before the call, and a call that could pass the cap is not made. There are 33 chats in `backend/evals/chat_cases.py`. They were written by AI, by the same builder that made the assistant, so they are a start, not a fair sample of real guests. Without a key the command stops and says that nothing was measured. `--fake` runs it with the stand-in to check the script itself, and says so in its output.

## Menu search (M-SRC-01)

Command: `make search-model` once, then `make eval-search ARGS=-v`. Run on 2027-01-01 on a Mac with 16 GB that was busy with other work (load average 25 to 67), twice, with the same hits both times. Times depend on that load.

Two ways to find dishes, alone and together ("both" is what the app does):

- **words:** Postgres full-text and trigram search over English, Hindi and romanised names.
- **meaning:** vectors from `multilingual-e5-small` (int8, 135 MB, on this machine's CPU), compared exactly, without an index.

30 test questions that were not used while tuning. **All 30 were written by AI, by the same builder that made the search and knew the menu.** No guest and no owner has been asked. "First" means that the first dish was right, "in 8" that a right one was among the first eight.

| Menu | Method | First | In 8 | English in 8 | Hindi in 8 | Hinglish in 8 | Median | 95th percentile |
|---|---|---|---|---|---|---|---|---|
| 42 dishes | words | 22/30 | 27/30 | 11/13 | 9/9 | 7/8 | 4 ms | 7 ms |
| | meaning | 25/30 | 30/30 | 13/13 | 9/9 | 8/8 | 5 ms | 6 ms |
| | both | 25/30 | 30/30 | 13/13 | 9/9 | 8/8 | 8 ms | 11 ms |
| 400 dishes | words | 20/30 | 26/30 | 10/13 | 9/9 | 7/8 | 20 ms | 37 ms |
| | meaning | 20/30 | 26/30 | 10/13 | 9/9 | 7/8 | 5 ms | 8 ms |
| | both | 24/30 | 27/30 | 11/13 | 9/9 | 7/8 | 21 ms | 36 ms |

The 25 questions used for tuning, 400 dishes: words 17 first and 23 in 8, meaning 14 and 20, both 17 and 22. Here "both" was no better than words alone.

What this says, and does not say:

- With 42 dishes either way is good enough. With 400, "both" puts the right dish first more often (24 against 20 on the test questions), but finds only one more within eight.
- "Both" at 400 dishes still missed "chickpeas", "something for dessert" and "kuch thanda peene ko" (something cold to drink).
- The sets are small: one question is 3 points. Questions by the builder are likely to be kinder than those of real guests. The 400 dishes are generated and more alike than a real menu.

| Cost of the vectors | 42 dishes | 400 dishes |
|---|---|---|
| Time to make them all | 0.5 s | 3.7 s |
| Whole menu as prompt text | 5,380 characters, 2,196 tokens | 46,878 characters, 19,352 tokens |

Tokens were counted with the search model's tokenizer. Claude counts differently. Memory of the API process went from about 200 MB to between 590 and 710 MB with the model loaded.

**Choice:** up to 60 dishes the whole menu goes into the prompt, and the search tool is there too. Above that, only the search tool. Each method was measured alone; which one makes a real model answer better is not measured.

One lesson: the int8 model gives slightly different vectors for the same text depending on what else is in the batch (similarity 0.9978). Texts are therefore turned into vectors one at a time, or results could not be repeated.
