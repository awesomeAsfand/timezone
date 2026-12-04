# Sample GeoNames data

A 150-city extract of the GeoNames dump, for quick first runs (`make import-sample`) and the
test suite. It holds the top 120 cities from `data/top_cities.csv` and 30 more that test slug
clashes, regional weekends and unusual UTC offsets.

`countryInfo.txt` and `admin1CodesASCII.txt` are unchanged copies; `cities15000.txt` keeps
only the selected rows, unchanged.

Source: [GeoNames](https://www.geonames.org/), downloaded 4 December 2026 from
<https://download.geonames.org/export/dump/>, licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The extract was made by selecting
rows; no values were changed.
