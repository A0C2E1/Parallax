# Visual Regression Testing

Captures screenshots of key dashboard states and compares them across code changes to catch unintended visual regressions.

## Setup

```bash
npm install -D @playwright/test
npx playwright install chromium
```

## Capture Baseline

First run establishes the reference screenshots:

```bash
npx playwright test visual-regression/ --update-snapshots
```

## Compare Against Baseline

Subsequent runs compare current rendering against the saved baseline:

```bash
npx playwright test visual-regression/
```

Failed tests generate a diff image in `test-results/` showing exactly what changed.

## Prerequisites

- Dashboard running locally at `http://localhost:3000`
- Database populated with sample data (at least one sweep completed)
- At least one candidate event exists (for evidence panel test)

## Test Scenarios

| Test | What it captures |
|------|-----------------|
| Default dark theme | Full dashboard with all panels |
| Light tactical theme | Theme switch visual |
| Evidence panel | Event detail with confidence ring |
| Keyboard shortcuts | Overlay modal |
| Node health panel | Cluster status cards |
| Architecture view | Interactive system diagram |

## Notes

- Visual tests are NOT part of the CI pipeline (they require a running dashboard with data)
- Run manually before releases to catch UI regressions
- `maxDiffPixels: 100` allows for minor rendering differences across environments
- Screenshots are stored in `visual-regression/screenshots/` (gitignored)
- Add `data-testid` attributes to components for reliable element selection
