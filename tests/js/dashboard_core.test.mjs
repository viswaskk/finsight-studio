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

test('getTabFilterOptions scopes cards, months, FYs, categories, and date bounds by tab', () => {
    const txs = [
        { date: '2025-05-01 10:00', month: '2025-05', card: 'Infinia', category: 'Food & Dining', account_type: 'credit', is_payment: false },
        { date: '2025-05-02 10:00', month: '2025-05', card: 'Infinia', category: 'Payment', account_type: 'credit', is_payment: true },
        { date: '2026-04-10 09:00', month: '2026-04', card: 'SBI Savings', category: 'Income', account_type: 'bank', is_payment: false },
    ];

    const creditOpts = core.getTabFilterOptions(txs, 'credit');
    assert.deepEqual(creditOpts.cards, ['Infinia']);
    assert.deepEqual(creditOpts.monthValues, ['2025-05']);
    assert.deepEqual(creditOpts.categories, ['Food & Dining']);
    assert.deepEqual(creditOpts.financialYears.map(f => f.value), ['FY-2025-26']);
    assert.equal(creditOpts.minDate, '2025-05-01');
    assert.equal(creditOpts.maxDate, '2025-05-02');

    const bankOpts = core.getTabFilterOptions(txs, 'bank');
    assert.deepEqual(bankOpts.cards, ['SBI Savings']);
    assert.deepEqual(bankOpts.monthValues, ['2026-04']);
    assert.deepEqual(bankOpts.categories, ['Income']);
    assert.deepEqual(bankOpts.financialYears.map(f => f.value), ['FY-2026-27']);
});

test('filterTransactions handles FY bounds, wide search, and tab payment rules', () => {
    const txs = [
        {
            date: '2026-03-31 18:00',
            month: '2026-03',
            description: 'UPI-12345',
            merchant: 'Swiggy',
            counterparty: 'Rahul',
            category: 'Food & Dining',
            card: 'Infinia',
            amount: -450,
            account_type: 'credit',
            is_payment: false,
        },
        {
            date: '2026-04-01 09:00',
            month: '2026-04',
            description: 'AMAZON INDIA',
            merchant: 'Amazon',
            counterparty: 'Amazon',
            category: 'Shopping',
            card: 'Infinia',
            amount: -1200,
            account_type: 'credit',
            is_payment: false,
        },
        {
            date: '2026-04-02 10:00',
            month: '2026-04',
            description: 'CREDIT CARD PAYMENT',
            merchant: 'Payment',
            counterparty: 'Payment',
            category: 'Payment',
            card: 'Infinia',
            amount: 1650,
            account_type: 'credit',
            is_payment: true,
        },
    ];

    const fy25 = core.filterTransactions(txs, { activeTab: 'credit', month: 'FY-2025-26' });
    assert.equal(fy25.length, 1);
    assert.equal(fy25[0].merchant, 'Swiggy');

    const byCounterparty = core.filterTransactions(txs, { activeTab: 'credit', searchQuery: 'rahul' });
    assert.equal(byCounterparty.length, 1);

    const byDate = core.filterTransactions(txs, { activeTab: 'credit', searchQuery: '01-04-2026' });
    assert.equal(byDate.length, 1);
    assert.equal(byDate[0].merchant, 'Amazon');

    const paymentsOnly = core.filterTransactions(txs, { activeTab: 'credit', category: 'Payment' });
    assert.equal(paymentsOnly.length, 1);
});

test('sortTransactions and paginateTransactions handle ordering and boundaries', () => {
    const txs = [
        { date: '2026-05-01 10:00', category: 'Travel', merchant: 'Uber', description: 'UBER', points: 10, amount: -200, card: 'B' },
        { date: '2026-05-03 10:00', category: 'Food', merchant: 'Swiggy', description: 'SWIGGY', points: 50, amount: -900, card: 'A' },
        { date: '2026-05-02 10:00', category: 'Shopping', merchant: 'Amazon', description: 'AMAZON', points: 20, amount: 100, card: 'C' },
    ];

    const byDateDesc = core.sortTransactions(txs, 0, false);
    assert.deepEqual(byDateDesc.map(t => t.merchant), ['Swiggy', 'Amazon', 'Uber']);

    const byAmtAsc = core.sortTransactions(txs, 4, true);
    assert.deepEqual(byAmtAsc.map(t => t.amount), [-900, -200, 100]);

    const p1 = core.paginateTransactions(byDateDesc, 1, 2);
    assert.equal(p1.items.length, 2);
    assert.equal(p1.totalPages, 2);
    assert.equal(p1.startIndex, 1);
    assert.equal(p1.endIndex, 2);

    const pClamped = core.paginateTransactions(byDateDesc, 99, 2);
    assert.equal(pClamped.page, 2);
    assert.equal(pClamped.items.length, 1);
    assert.equal(pClamped.startIndex, 3);
    assert.equal(pClamped.endIndex, 3);

    const showAll = core.paginateTransactions(byDateDesc, 1, 0);
    assert.equal(showAll.items.length, 3);
    assert.equal(showAll.totalPages, 1);
});

test('transactionsToCsv quotes RFC-4180 values and neutralizes formula injection on text cells', () => {
    const txs = [
        {
            date: '2026-05-01 10:00',
            category: 'Food & Dining',
            merchant: '=SUM(A1)',
            description: '+cmd, "quoted"\nline2',
            points: 5,
            amount: -340.5,
            card: '@Infinia',
        },
    ];
    const csv = core.transactionsToCsv(txs, 'credit');
    const lines = csv.split('\r\n');
    assert.equal(lines[0], 'Date,Category,Merchant,Description,Points,Amount,Card');
    assert.ok(csv.includes("'=SUM(A1)"));
    assert.ok(csv.includes(`"'+cmd, ""quoted""\nline2"`));
    assert.ok(csv.includes("'@Infinia"));
    // Numeric negative amount must remain unescaped numeric string
    assert.ok(csv.includes(',5,-340.5,'));
});

test('5000-row filter + sort + paginate executes within 250ms budget', () => {
    const rows = [];
    for (let i = 0; i < 5000; i++) {
        rows.push({
            date: `2026-05-${String((i % 28) + 1).padStart(2, '0')} 12:00`,
            month: '2026-05',
            description: i % 2 === 0 ? `SWIGGY ORDER ${i}` : `AMAZON ORDER ${i}`,
            merchant: i % 2 === 0 ? 'Swiggy' : 'Amazon',
            counterparty: 'Merchant',
            category: i % 2 === 0 ? 'Food & Dining' : 'Shopping',
            card: 'Infinia (*1234)',
            points: i % 10,
            amount: -(100 + (i % 500)),
            account_type: 'credit',
            is_payment: false,
        });
    }

    const start = performance.now();
    const filtered = core.filterTransactions(rows, { activeTab: 'credit', searchQuery: 'swiggy' });
    const sorted = core.sortTransactions(filtered, 4, true);
    const paged = core.paginateTransactions(sorted, 1, 100);
    const elapsed = performance.now() - start;

    assert.equal(filtered.length, 2500);
    assert.equal(paged.items.length, 100);
    assert.ok(elapsed < 250, `Expected <250ms, took ${elapsed.toFixed(1)}ms`);
});

test('detectRecurringTransactions identifies monthly subscriptions and filters non-recurring spend', () => {
    const txs = [
        // Qualifying fixed subscription across 3 months
        { date: '2026-01-05', merchant: 'Netflix', category: 'Entertainment', amount: -649, is_payment: false },
        { date: '2026-02-05', merchant: 'NETFLIX', category: 'Entertainment', amount: -649, is_payment: false },
        { date: '2026-03-05', merchant: 'Netflix', category: 'Entertainment', amount: -649, is_payment: false },

        // Qualifying slight variance (<15%) utility across 4 months
        { date: '2026-01-12', merchant: 'Jio Fiber', category: 'Utilities', amount: -999, is_payment: false },
        { date: '2026-02-11', merchant: 'Jio Fiber', category: 'Utilities', amount: -1020, is_payment: false },
        { date: '2026-03-13', merchant: 'Jio Fiber', category: 'Utilities', amount: -980, is_payment: false },
        { date: '2026-04-12', merchant: 'Jio Fiber', category: 'Utilities', amount: -1001, is_payment: false },

        // Excluded: high variance (>15% CV and spread)
        { date: '2026-01-08', merchant: 'Amazon', category: 'Shopping', amount: -300, is_payment: false },
        { date: '2026-02-09', merchant: 'Amazon', category: 'Shopping', amount: -4500, is_payment: false },
        { date: '2026-03-10', merchant: 'Amazon', category: 'Shopping', amount: -950, is_payment: false },

        // Excluded: only 2 distinct months
        { date: '2026-01-20', merchant: 'CultFit', category: 'Healthcare', amount: -1500, is_payment: false },
        { date: '2026-02-20', merchant: 'CultFit', category: 'Healthcare', amount: -1500, is_payment: false },

        // Excluded: irregular frequent cadence (weekly -> median gap < 20 days)
        { date: '2026-01-02', merchant: 'Swiggy', category: 'Food & Dining', amount: -400, is_payment: false },
        { date: '2026-01-09', merchant: 'Swiggy', category: 'Food & Dining', amount: -410, is_payment: false },
        { date: '2026-02-03', merchant: 'Swiggy', category: 'Food & Dining', amount: -395, is_payment: false },
        { date: '2026-02-10', merchant: 'Swiggy', category: 'Food & Dining', amount: -405, is_payment: false },
        { date: '2026-03-04', merchant: 'Swiggy', category: 'Food & Dining', amount: -400, is_payment: false },
        { date: '2026-03-11', merchant: 'Swiggy', category: 'Food & Dining', amount: -400, is_payment: false },

        // Excluded on credit tab because is_payment=true
        { date: '2026-01-15', merchant: 'HDFC BillPay', category: 'Payment', amount: -10000, is_payment: true },
        { date: '2026-02-15', merchant: 'HDFC BillPay', category: 'Payment', amount: -10000, is_payment: true },
        { date: '2026-03-15', merchant: 'HDFC BillPay', category: 'Payment', amount: -10000, is_payment: true },
    ];

    const creditRes = core.detectRecurringTransactions(txs, 'credit');
    assert.equal(creditRes.items.length, 2);
    assert.equal(creditRes.items[0].merchant, 'Jio Fiber');
    assert.equal(creditRes.items[0].occurrences, 4);
    assert.equal(creditRes.items[0].avgAmount, 1000);
    assert.equal(creditRes.items[0].lastDate, '2026-04-12');
    assert.equal(creditRes.items[1].merchant, 'Netflix');
    assert.equal(creditRes.items[1].avgAmount, 649);
    assert.equal(creditRes.totalMonthly, 1649);

    // On bank tab, recurring is_payment outflows (e.g., Autopay/SIP) are included
    const bankRes = core.detectRecurringTransactions(txs, 'bank');
    assert.equal(bankRes.items.length, 3);
    assert.equal(bankRes.items[0].merchant, 'HDFC BillPay');
});

test('computeBudgetStatus computes ok/warning/exceeded and scales by activeMonthCount', () => {
    const txs = [
        { category: 'Food & Dining', amount: -8500, is_payment: false },
        { category: 'Food & Dining', amount: 500, is_payment: false }, // refund ignored in spend sum
        { category: 'Entertainment', amount: -1200, is_payment: false },
        { category: 'Payment', amount: -50000, is_payment: true },
    ];
    const budgets = {
        'Food & Dining': 10000,   // 85% -> warning (for 1 month)
        'Entertainment': 1000,    // 120% -> exceeded (for 1 month)
        'Groceries': 5000,        // 0% -> ok
    };

    const singleMonth = core.computeBudgetStatus(txs, budgets, 'credit', 1);
    assert.equal(singleMonth.length, 3);
    assert.equal(singleMonth[0].category, 'Entertainment');
    assert.equal(singleMonth[0].status, 'exceeded');
    assert.equal(singleMonth[0].remaining, -200);

    assert.equal(singleMonth[1].category, 'Food & Dining');
    assert.equal(singleMonth[1].status, 'warning');
    assert.equal(Math.round(singleMonth[1].pct), 85);

    assert.equal(singleMonth[2].category, 'Groceries');
    assert.equal(singleMonth[2].status, 'ok');
    assert.equal(singleMonth[2].spent, 0);

    // Across 2 active months, monthly limits double
    const twoMonths = core.computeBudgetStatus(txs, budgets, 'credit', 2);
    const ent2 = twoMonths.find(b => b.category === 'Entertainment');
    assert.equal(ent2.limit, 2000);
    assert.equal(ent2.pct, 60);
    assert.equal(ent2.status, 'ok');
});

