import { test, expect } from '@playwright/test';

test('shell B0: carga con CSP estricta y el tema alterna', async ({ page }) => {
  const violaciones: string[] = [];
  page.on('console', msg => {
    if (msg.type() === 'error' && msg.text().includes('Content Security Policy')) {
      violaciones.push(msg.text());
    }
  });

  const resp = await page.goto('/');
  expect(resp?.headers()['content-security-policy']).toContain("script-src 'self'");

  await expect(page.locator('h1')).toHaveText('Panel SSI');
  await expect(page.locator('code')).toHaveText('login');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');

  await page.click('button.btn'); // prueba que el build CSP de Alpine ejecuta metodos
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  expect(violaciones, `Violaciones de CSP: ${violaciones.join(' | ')}`).toEqual([]);
});
