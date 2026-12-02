# Changelog

All notable changes are listed here. The project follows [Semantic Versioning](https://semver.org/):
`MAJOR.MINOR.PATCH`. Versions below 1.0 may still change the data format or card options between minor
versions; every database upgrade makes a backup copy first.

## [Unreleased]

## [0.5.0] - 2026-12-02

### Added
- Link import reads schema.org microdata (`itemprop`) when a page has no JSON-LD, for example ichkoche.at.
  Bold headings inside the steps become sections. On ichkoche.at the teaser, the original photo and the
  ingredient groups (with notes such as "rot") come from the page's shopping-list data.

## [0.4.1] - 2026-10-29

### Fixed
- Cards no longer stay broken when they load while Home Assistant is still starting: the backend answers
  `not_ready`, and the cards retry with backoff (1, 2, 4, 8, 16 s), then show an error with a "Try again" button.
  After Home Assistant reconnects (restart, app resume) the cards resubscribe and reload.

### Changed
- The card bundle is cached for good under its versioned URL (`?v=...`), so it loads faster on mobile networks.

## [0.4.0] - 2026-10-24

### Added
- Recipe from photos: photograph a cookbook page in the import dialog (up to 4 photos); a Home Assistant AI task
  reads it and returns a draft to review. Any AI task entity with image support can be chosen in the options
  (for example Google Gemini); empty uses the default AI task. Photos are not kept; recipes from photos are not shareable.

## [0.3.0] - 2026-10-24

### Added
- Everybody can add a note to any dish. It is appended with name and date; others cannot change it.
- Link import: categories named by the page are suggested as new categories (switchable in the editor);
  support for gusto.at style pages (Next.js data without JSON-LD); amounts that only exist in the page's
  ingredient list are used; ingredient groups of the page are kept.
- "Select all / none" for the ingredients that go onto the shopping list.

### Changed
- **Permissions:** only the creator and administrators can edit or delete a dish. The starter dishes and dishes
  added by others are read-only for other users (before, starter dishes could be edited by everybody).
- No ingredient is preselected for the shopping list any more.

### Fixed
- Import: template leftovers such as `{{ link("RZT", "1829", "Powidl") }}` and escaped links in the steps now
  become plain text; commas inside parentheses ("Weizenmehl (glatt, W480)") no longer split the ingredient;
  page furniture (CSS, "Gefällt dir das Rezept?", share links) inside the instructions is dropped, and a single
  section that only repeats the dish name is removed.

## [0.2.0] - 2026-10-24

### Added
- Photos for all 20 starter dishes (Wikimedia Commons, CC0/CC BY/CC BY-SA, credits in `starter_images/ATTRIBUTION.md`).
  Starter dishes that earlier versions created without a photo get theirs once after the update.
- Optional link button on the meal wishes card, left of "+ Wish": freely configurable label, icon and
  action (navigate to a page or dashboard, open an entity, URL, ...); hidden unless `show_link_button` is on.

### Changed
- Starter dishes are added automatically on the first start of an empty library (no button needed).
- Fullscreen dialogs respect the phone safe areas, dialogs are always opaque, `--dw-*` theming variables
  and CSS parts, input colours, fixed sensor entity IDs, empty state of the recipe card.

## [0.1.0] - 2026-10-24

First release.

### Added
- Recipe library with photos (camera or upload), categories, search and filters; fast with 1,000+ dishes.
- Recipe view with servings scaling, step-by-step cook mode and notes.
- Import from a link (schema.org recipe data) including the photo.
- Meal wishes per Home Assistant user with notes; "cooked" completes them.
- Shopping list: scaled ingredients into any `todo` list with duplicate protection, plus the services
  `dishwish.add_to_shopping_list` and `dishwish.add_open_wishes_to_shopping_list`.
- Sensors for open wishes and number of dishes; events `dishwish_wish_added` and `dishwish_wishes_completed`.
- Cards `dishwish-library-card`, `dishwish-wishes-card` and `dishwish-recipe-card` with visual editors.
- 20 German and Austrian starter dishes (German and English) added on the first start of an empty library;
  service `dishwish.import_starter_recipes` adds missing ones later.
- English and German user interface; theming through `--dw-*` CSS variables and CSS parts.
- Brand images, HACS support, GitHub Actions (tests, hassfest, HACS validation, release).