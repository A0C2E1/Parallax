/**
 * Visual regression tests for the Orbital SIGINT dashboard.
 *
 * Captures full-page and component screenshots for comparison across changes.
 * Requires a running dashboard at http://localhost:3000 with sample data.
 *
 * Run:
 *   npx playwright test visual-regression/ --update-snapshots  (baseline)
 *   npx playwright test visual-regression/                     (compare)
 */

import { test, expect } from '@playwright/test';

const BASE_URL = process.env.DASHBOARD_URL || 'http://localhost:3000';

test.describe('Dashboard Visual Regression', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(BASE_URL);
    await page.waitForLoadState('networkidle');
    // Wait for map to load
    await page.waitForTimeout(2000);
  });

  test('default dark theme — full dashboard', async ({ page }) => {
    await expect(page).toHaveScreenshot('dashboard-default.png', {
      maxDiffPixels: 100,
      fullPage: true,
    });
  });

  test('light tactical theme', async ({ page }) => {
    // Open settings
    await page.click('button[title="Settings"]');
    await page.waitForSelector('.settings-panel');
    // Click light tactical theme card
    await page.click('.theme-card:nth-child(2)');
    await page.waitForTimeout(500);
    // Close settings
    await page.click('.settings-panel__close');
    await page.waitForTimeout(500);

    await expect(page).toHaveScreenshot('dashboard-light-theme.png', {
      maxDiffPixels: 100,
      fullPage: true,
    });
  });

  test('evidence panel open', async ({ page }) => {
    // Click first alert card to open evidence panel
    const alertCard = page.locator('.alert-card').first();
    if (await alertCard.isVisible()) {
      await alertCard.click();
      await page.waitForSelector('.evidence');
      await page.waitForTimeout(500);

      await expect(page).toHaveScreenshot('evidence-panel.png', {
        maxDiffPixels: 100,
        fullPage: true,
      });
    }
  });

  test('keyboard shortcuts overlay', async ({ page }) => {
    await page.keyboard.press('?');
    await page.waitForSelector('.shortcut-overlay');

    await expect(page.locator('.shortcut-modal')).toHaveScreenshot('shortcuts-overlay.png', {
      maxDiffPixels: 50,
    });
  });

  test('node health panel', async ({ page }) => {
    await page.click('button[title="Cluster status"]');
    await page.waitForSelector('.health-panel');

    await expect(page.locator('.health-panel')).toHaveScreenshot('node-health.png', {
      maxDiffPixels: 100,
    });
  });

  test('architecture view', async ({ page }) => {
    await page.click('button[title="System architecture"]');
    await page.waitForSelector('.arch-panel');

    await expect(page.locator('.arch-panel')).toHaveScreenshot('architecture-view.png', {
      maxDiffPixels: 100,
    });
  });

  test('sidebar collapsed (medium viewport)', async ({ page }) => {
    await page.setViewportSize({ width: 1200, height: 800 });
    await page.waitForTimeout(500);

    await expect(page).toHaveScreenshot('sidebar-collapsed.png', {
      maxDiffPixels: 100,
      fullPage: true,
    });
  });

  test('mobile layout', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await page.waitForTimeout(500);

    await expect(page).toHaveScreenshot('mobile-layout.png', {
      maxDiffPixels: 100,
      fullPage: true,
    });
  });
});
