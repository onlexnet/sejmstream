# Registry source provenance

## Source and attribution

Source: Główny Urząd Statystyczny (GUS, Statistics Poland), territorial register TERYT, official full files ("pliki pełne") at <https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/baza_teryt/uzytkownicy_indywidualni/pobieranie/pliki_pelne.aspx>.

Attribution: "Źródło: Główny Urząd Statystyczny, rejestr TERYT (SIMC, TERC, WMRODZ), stan na 2026-01-01, pobrano 2026-11-09."

The archives in `sources/` are committed unmodified. Only their file names were shortened; the original names are listed below.

## Terms of reuse

GUS states that the TERYT register is public ("Rejestr terytorialny TERYT jest jawny") and offers the TERC, SIMC and ULIC catalogs free of charge to all users through its website ([formy i zasady udostępniania](https://eteryt.stat.gov.pl/eTeryt/rejestr_teryt/udostepnianie_danych/formy_i_zasady_udostepniania/formy_i_zasady_udostepniania.aspx)). The download page itself states no licence.

GUS publishes the same register catalogs (TERC, SIMC, ULIC, WMRODZ and NTS) on the national open-data portal under **CC BY 4.0**, in dataset 747, [Dostęp do danych rejestrowych TERYT poprzez usługę sieciową - interfejsy API](https://dane.gov.pl/pl/dataset/747,dostep-do-danych-rejestrowych-teryt-poprzez-usuge-sieciowa-interfejsy-api). That dataset also sets the portal's reuse condition requiring the time the information was created and obtained to be stated. This repository relies on that licence and meets it with the attribution above, which names GUS, the registry effective date and the download date.

Caveat: dataset 747 describes access through the TERYT web service. It is applied here to the full-file downloads because they carry the same catalogs from the same publisher and no other terms were found (checked 2026-12-11). If GUS publishes different terms for the full files, review this decision. The fallback is the blob-storage option in the change design (D2).

## Archives

Downloaded 2026-11-09. SIMC and TERC have catalog and row effective date 2026-01-01. WMRODZ has effective date 2013-02-28; its type codes are compatible with the 2026-01-01 catalogs.

| Archive | Original download name | Archive SHA-256 | XML member | XML SHA-256 | Records |
| --- | --- | --- | --- | --- | --- |
| `sources/2026-01-01/SIMC.zip` | `SIMC_Urzedowy_2026-11-09.zip` | `68ee0b064c2950438c100e2456d435769280a6f2af34aac90086d1f03252398e` | `SIMC_Urzedowy_2026-11-09.xml` | `6e4e9aeed6caf4876c977cb0e28b7a5ec76d883c581ea215ee9a6b69c2929c06` | 101865 |
| `sources/2026-01-01/TERC.zip` | `TERC_Urzedowy_2026-11-09.zip` | `4180da217fcfb31a257bd9eaf98b1996c37f92b4d9b8357748c3decd6573a0e3` | `TERC_Urzedowy_2026-11-09.xml` | `84d4419a4e3018eb0de40298ed9c839fe3f39b33ffec197cb025a00dae02da0a` | 4360 |
| `sources/2026-01-01/WMRODZ.zip` | `WMRODZ_2026-11-09.zip` | `51192b594aa387f98e547450e5ff959d6a4bcc3d06eeadf14bdc69142d6002f4` | `WMRODZ_2026-11-09.xml` | `a023269b2db421a0f54fbf86ead3e9dbd5b56aa0e761948d90369576aa96de39` | 12 |

Each archive also contains a CSV export of the same catalog, which the importer does not use. The XML hashes equal those recorded for the full sources in `acceptance/fixtures/provenance.md`, so the acceptance subset was taken from these same downloads.

Importing the three XML members with registry date 2026-01-01 yields snapshot `b4832deeec43742d04aa5d25a287b6b07cfa12c3bff6b6eee6b853f603f4e582`, pinned in `manifest.json`.
