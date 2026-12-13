import test from 'node:test';
import assert from 'node:assert/strict';
import core from '../../templates/dashboard_assets/dashboard_core.js';

test('escapeHtml escapes HTML special characters safely', () => {
    const raw = `<img src=x onerror="alert('xss')">&`;
    const escaped = core.escapeHtml(raw);
    assert.equal(escaped, '&lt;img src=x onerror=&quot;alert(&#39;xss&#39;)&quot;&gt;&amp;');
    assert.equal(core.escapeHtml(null), '');
    assert.equal(core.escapeHtml(undefined), '');
});

test('sanitizeInsightHtml blocks dangerous tags/attributes and preserves safe formatting', () => {
    const payload = '<img src=x onerror=alert(1)><script>alert(2)</script><strong onclick=alert(3)>Bad</strong>';
    const clean = core.sanitizeInsightHtml(payload);
    assert.ok(!clean.includes('<img'));
    assert.ok(!clean.includes('<script'));
    assert.ok(!clean.includes('<strong onclick'));
    assert.ok(clean.includes('&lt;img src=x onerror=alert(1)&gt;'));

    const allowed = 'Spent <strong>₹1,500</strong> on <em>Swiggy</em>.';
    assert.equal(core.sanitizeInsightHtml(allowed), allowed);

    assert.equal(core.sanitizeInsightHtml('<strong>unclosed'), '<strong>unclosed</strong>');
    assert.equal(core.sanitizeInsightHtml('<strong><em>nested</strong>'), '<strong><em>nested</em></strong>');
});

test('computeCreditKPIs preserves sign when refunds exceed debits', () => {
    const txs = [
        { amount: -400, points: 4, is_payment: false, month: '2026-05' },
        { amount: 1200, points: 0, is_payment: false, month: '2026-05' },
        { amount: 5000, points: 0, is_payment: true, month: '2026-05' },
    ];
    const kpis = core.computeCreditKPIs(txs);
    assert.equal(kpis.totalDebited, 400);
    assert.equal(kpis.totalCredited, 1200);
    assert.equal(kpis.netSpend, -800);
    assert.equal(kpis.avgMonthlySpend, -800);
    assert.equal(kpis.totalPoints, 4);
    assert.equal(kpis.paymentCredited, 5000);
});

test('computeBankKPIs includes bank outflows even if marked payment-like', () => {
    const txs = [
        { amount: 75000, is_payment: false, month: '2026-05' },
        { amount: -15000, is_payment: false, month: '2026-05' },
        { amount: -5000, is_payment: true, month: '2026-05' },
    ];
    const kpis = core.computeBankKPIs(txs);
    assert.equal(kpis.totalInflow, 75000);
    assert.equal(kpis.totalOutflow, 20000);
    assert.equal(kpis.netSavings, 55000);
    assert.ok(Math.abs(kpis.savingsRate - (55000 / 75000) * 100) < 1e-9);
});
