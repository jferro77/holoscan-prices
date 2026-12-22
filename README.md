# Weekly Pokémon TCG prices

One TCGplayer market price a week for every Pokémon product since 8 February 2024, in one small file per set. The Holoscan app draws its price charts with them. The format is described in [`update.py`](update.py).

Prices come from the daily archives of [TCGCSV](https://tcgcsv.com), a free, one-person project. Thank you! TCGCSV and TCGplayer are not affiliated with this project. Prices are in US dollars, for English cards, and carry no guarantee.

`update.py` asks for one archive a week and never for the same one twice. Please do not point apps at tcgcsv.com's archives.

    python update.py data        # needs curl and 7z
    python -m unittest test_update
