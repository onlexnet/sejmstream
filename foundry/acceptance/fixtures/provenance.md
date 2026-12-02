# Registry fixture provenance

Source: Główny Urząd Statystyczny, official TERYT downloads at <https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/baza_teryt/uzytkownicy_indywidualni/pobieranie/pliki_pelne.aspx>, retrieved 2026-11-09. These are attributed official registry records, not model-generated reference data.

The downloaded archives were `SIMC_Urzedowy_2026-11-09.zip`, `TERC_Urzedowy_2026-11-09.zip`, and `WMRODZ_2026-11-09.zip`. Their XML catalog and row effective dates are 2026-01-01 for SIMC/TERC and 2013-02-28 for WMRODZ. Download date is not effective date.

| Full source XML | SHA-256 | Records |
| --- | --- | --- |
| SIMC | `6e4e9aeed6caf4876c977cb0e28b7a5ec76d883c581ea215ee9a6b69c2929c06` | 101865 |
| TERC | `84d4419a4e3018eb0de40298ed9c839fe3f39b33ffec197cb025a00dae02da0a` | 4360 |
| WMRODZ | `a023269b2db421a0f54fbf86ead3e9dbd5b56aa0e761948d90369576aa96de39` | 12 |

The committed subset preserves every exact-name SIMC candidate for Łódź, Opole, and Jemna, the parent record Nowe Załubice, their required administrative rows, and all locality types. XML whitespace is normalized; field values are unchanged. This is a ten-locality subset, not the full registry.

Source review checks: `0957650` is the city Łódź (`RM=96`); `0595016` is the village Łódź in gmina Stęszew (`RM=01`), with two more non-city Łódź records. `0965016` is the city Opole (`RM=96`); `0017779` and `0415304` are villages and `0007730` is a hamlet, all named Opole. `0855434` is village Jemna. These checks use source fields and WMRODZ, independently of the extractor. Additional human review is encouraged before treating the initial evaluation set as a release gate.
