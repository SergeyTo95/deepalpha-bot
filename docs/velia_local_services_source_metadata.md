# Local places: public map contacts and hours

The Local Places Agent continues to use the existing OpenStreetMap/Overpass
and Wikidata query/cache limits. No additional API, external call, model or
server is introduced for this feature.

## Source data (not a live status)

- OpenStreetMap POIs are displayed with ODbL attribution and a link to the
  corresponding source record. See
  <https://www.openstreetmap.org/copyright>.
- The weekly schedule display recognizes a conservative, independently
  implemented subset of the documented
  [opening_hours](https://wiki.openstreetmap.org/wiki/Key:opening_hours)
  syntax: weekday selections/ranges, split time spans, overnight intervals,
  explicit closed days and 24/7. Conflicting/overriding/holiday/seasonal or
  unsupported rules are not interpreted. A parsed schedule is a listed
  schedule in the venue's local time, never a verified "open now" claim.
- [phone](https://wiki.openstreetmap.org/wiki/Key:phone) and contact:phone
  are used only when named venue tags contain one unambiguous international
  number (explicit plus prefix and digits with optional spaces/hyphens).
  No home/mobile/emergency tags, country inference, extensions or automatic
  dialling. Formatting does not establish ownership, validity or currency of
  the number; the user chooses whether to open their dialler.
- Exact map object IDs are deduplicated. Different OSM object types are
  considered duplicate representations only when names and categories
  match very closely in location (15 m) with the same specific Wikidata
  entity, or the same public phone and complete street/house number.
  Conflicting contact/schedule/address metadata is not merged. The
  comparison-only address and entity identifier are not included in results.
- No ratings, price, stock, availability, credentials, appointments or
  live opening status are asserted. No opening-status calculation is
  performed in the device timezone.

The inspected libraries opening-hours-rs and libphonenumber are useful for
future broader parsing and verification, but not bundled here. The
dependency-free conservative subset avoids additional packages and new
license notices. Tests cover source-only controls, unsupported rules,
overnight display, invalid/multiple phone numbers and exact duplicates.
