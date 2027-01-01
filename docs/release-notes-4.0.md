# Bača 4.0

1 January 2027

This release coordinates Bača with Abjad 4.0 and rmakers 4.0. Use Python
3.14 or later and LilyPond 2.26.0 or later. Install Bača from its GitHub
tag with Git available on your path.

```sh
python -m pip install "abjad==4.0" "rmakers==4.0" "baca @ git+https://github.com/trevorbaca/baca.git@4.0"
```

## Building scores

- The distribution includes Bača’s LilyPond resources and declares its
  dependencies on Abjad, rmakers and Black. Include paths containing
  spaces reach LilyPond as single arguments.
- Section and score checks report failures and can write incremental JSON
  results. Checks can verify standalone sections and assembled scores
  against compiler results and PDF output.
- Build diagnostics retain the original LilyPond log. Filtering familiar
  hairpin and glissando warnings preserves unrelated diagnostics.
- Score preparation avoids repeated work when grouping rests, positioning
  clefs and checking persistent indicators.

If your score assigns material by timespan, compare the rebuilt music with
your previous engraving. The [timespan migration guide](https://abjad.github.io/appendices/timespans-4.html)
covers layer assignment, reflection and clipping. See the
[Abjad 4.0 release notes](https://github.com/Abjad/abjad/releases/tag/4.0)
for changes to formatting and persistence.
