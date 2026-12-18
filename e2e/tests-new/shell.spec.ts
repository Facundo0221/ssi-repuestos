import { test, expect } from '@playwright/test';

test('CSP estricta y redireccion a login sin sesion', async ({ page }) => {
  const violaciones: string[] = [];
  page.on('console', msg => {
    if (msg.type() === 'error' && msg.text().includes('Content Security Policy')) {
      violaciones.push(msg.text());
    }
  });

  const resp = await page.goto('/');
  expect(resp?.headers()['content-security-policy']).toContain("script-src 'self'");

  await expect(page).toHaveURL(/#\/login/);
  await expect(page.locator('form.login-form')).toBeVisible();
  await expect(page.locator('h1')).toHaveText('Panel SSI');

  expect(violaciones, `Violaciones de CSP: ${violaciones.join(' | ')}`).toEqual([]);
});
