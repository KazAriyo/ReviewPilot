# Witness-gated review: results

The analysis scripts named below ran on `frozen/v0.6.1` and are kept on `archive/before-simplification`.

Outputs of the pre-registered C6 experiment (`docs/preregistration-witness.md`), computed from the archived runs on
the `results` branch:

- Evaluate run 47967308133 (`frozen/v0.6`): Claude Haiku 5.5 three times and Claude Sonnet 5.5 once.
- Evaluate run 47967331555 (`frozen/v0.6`): gpt-oss-20b once.
- Evaluate run 47982722504 (`frozen/v0.6.1`): the four cases repeated under deviation 11.

`final-<model>.json` is the registered analysis:

```
python analysis/witness_analysis.py <runs> --model <model> --real D5 --clean D1-clean,D4-clean \
    --exclude benchmark/d5_dev.txt
```

`explore-<model>.json` is exploratory and was not registered (`analysis/witness_exploratory.py`):

- false witnesses by kind and set;
- precision on real bugs by witness outcome;
- how often witnesses on confirmed and on false comments pass once the developer's fix is applied.

`errored_reviews` counts the reviews of the four cases in the first runs that had no environment. Their repeats in
run 47982722504 are included in every other figure.
