# Image briefs: "By the book"

*Article: `pyvar-basel-corrections-medium-article.md`. The files are in `assets/basel-corrections/`, numbered in reading order. Adding, moving or removing a picture renumbers the ones after it. Medium drops markdown tables, so both tables are pictures. Every picture except the hero is drawn by `scripts/generate_basel_article_figure.py`, which computes its numbers. The caption of each picture is text in the article (the picture's title), never drawn in the file; the alt text is the line inside its `![...]`.*

## The pictures, in the order of the article

| File | Size | Kind | What it shows |
|---|---|---|---|
| `basel-01-hero.png` | 1400 x 788 | illustration | A presenter with an open rulebook points at a traffic light, red lamp lit, beside the Pyvar calculator. Banner: "By the Book", "Checked Against the Basel Text". Screen: "Correlation −0.97", "P&L attribution test", "Red". Panels: "The model" rising, "The desk" falling. |
| `basel-02-three-numbers.png` | 2800 x 1040 | three cards | −0.97, the correlation of a model that moves against its desk; 250 trading days; 225 basis points. |
| `basel-03-opposite-desk.png` | 2800 x 1576 | chart | 250 simulated days, twice: the model follows the desk (+0.97, green before and now) and moves against it (−0.97, green before, red now). |
| `basel-04-four-desks.png` | 1746 wide | table | Four simulated desks: correlation, KS, zone before, zone now. |
| `basel-05-long-shock.png` | 1746 wide | table | Steepener and flattener of the ALM tutorial's bank at 150 and 225 basis points. |
| `basel-06-three-checks.png` | 2800 x 1040 | three cards | Basel's own examples; both sides of every limit; a separate calculation. |

## Headline cards (2400 x 1350, for social posts)

`basel-card-minus-097.png`, `basel-card-250-days.png`, `basel-card-225-bp.png`: one number in large type with its line, as in the three-number picture.

## Numbers that must stay true if the article changes

- Every number in pictures 03 to 05, and the −0.97, comes from the engine and from the simulated desks (seed 2026). `tests/test_basel_corrections_article.py` compares the alt texts and the article's code block with it.
- "Before" is the rule the API used until 2 January 2027; the long-rate default changed on 31 December 2026.
- The hero is the one picture with a number typed by hand: −0.97, the opposite desk's correlation to two decimals.
