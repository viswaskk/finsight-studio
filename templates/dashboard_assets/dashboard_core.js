(function (root, factory) {
    const api = factory();
    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
    root.FinSightCore = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    'use strict';

    const HTML_ESCAPE_MAP = {
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    };

    const MONTH_NAMES = [
        'January', 'February', 'March', 'April', 'May', 'June',
        'July', 'August', 'September', 'October', 'November', 'December'
    ];

    function escapeHtml(value) {
        if (value === null || value === undefined) {
            return '';
        }
        return String(value).replace(/[&<>"']/g, function (ch) {
            return HTML_ESCAPE_MAP[ch];
        });
    }

    function sanitizeInsightHtml(raw) {
        if (raw === null || raw === undefined) {
            return '';
        }
        const input = String(raw);
        const tokenRe = /(<\/?(?:strong|em)>)/gi;
        const parts = input.split(tokenRe);
        const stack = [];
        let out = '';

        for (let i = 0; i < parts.length; i++) {
            const part = parts[i];
            if (!part) continue;

            if (i % 2 === 1) {
                const lower = part.toLowerCase();
                if (lower === '<strong>' || lower === '<em>') {
                    const tag = lower === '<strong>' ? 'strong' : 'em';
                    stack.push(tag);
                    out += '<' + tag + '>';
                } else if (lower === '</strong>' || lower === '</em>') {
                    const tag = lower === '</strong>' ? 'strong' : 'em';
                    const idx = stack.lastIndexOf(tag);
                    if (idx !== -1) {
                        while (stack.length > idx) {
                            const popped = stack.pop();
                            out += '</' + popped + '>';
                        }
                    } else {
                        out += escapeHtml(part);
                    }
                } else {
                    out += escapeHtml(part);
                }
            } else {
                out += escapeHtml(part);
            }
        }

        while (stack.length > 0) {
            out += '</' + stack.pop() + '>';
        }
        return out;
    }

    function sanitizeCssSlug(text) {
        return String(text || '')
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '-')
            .replace(/^-|-$/g, '') || 'uncategorized';
    }

    function getIndianFY(dateStr) {
        const year = parseInt(String(dateStr).substring(0, 4), 10);
        const month = parseInt(String(dateStr).substring(5, 7), 10);
        if (month >= 4) {
            const nextYearShort = String(year + 1).substring(2, 4);
            return {
                value: 'FY-' + year + '-' + nextYearShort,
                label: 'FY ' + year + '-' + nextYearShort,
                start: year + '-04-01',
                end: (year + 1) + '-03-31'
            };
        }
        const prevYear = year - 1;
        const yearShort = String(year).substring(2, 4);
        return {
            value: 'FY-' + prevYear + '-' + yearShort,
            label: 'FY ' + prevYear + '-' + yearShort,
            start: prevYear + '-04-01',
            end: year + '-03-31'
        };
    }

    function getUniqueFinancialYears(transactions) {
        const fys = {};
        for (let i = 0; i < transactions.length; i++) {
            const tx = transactions[i];
            if (tx && tx.date) {
                const fyObj = getIndianFY(tx.date);
                if (!fys[fyObj.value]) {
                    fys[fyObj.value] = fyObj;
                }
            }
        }
        return Object.values(fys).sort(function (a, b) {
            return b.value.localeCompare(a.value);
        });
    }

    function getFYBounds(fyValue) {
        const parts = String(fyValue).split('-');
        const startYear = parseInt(parts[1], 10);
        const endYear = startYear + 1;
        return {
            start: startYear + '-04-01',
            end: endYear + '-03-31'
        };
    }

    function formatToDMY(isoDateStr) {
        if (!isoDateStr) return '';
        const parts = String(isoDateStr).split(' ');
        const datePart = parts[0];
        const timePart = parts[1] || '';

        const dateComponents = datePart.split('-');
        if (dateComponents.length !== 3) return String(isoDateStr);

        return dateComponents[2] + '-' + dateComponents[1] + '-' + dateComponents[0] + (timePart ? ' ' + timePart : '');
    }

    function formatMonthLabel(monthKey) {
        const parts = String(monthKey).split('-');
        if (parts.length !== 2) return String(monthKey);
        const monthIdx = parseInt(parts[1], 10) - 1;
        const name = MONTH_NAMES[monthIdx] || parts[1];
        return name + ' ' + parts[0];
    }

    function getTabFilterOptions(allTransactions, activeTab) {
        const tabTransactions = allTransactions.filter(function (tx) {
            return (tx.account_type || 'credit') === activeTab;
        });

        const cardsSet = new Set();
        const monthsSet = new Set();
        const categoriesSet = new Set();
        let minDate = '';
        let maxDate = '';

        for (let i = 0; i < tabTransactions.length; i++) {
            const tx = tabTransactions[i];
            if (tx.card) cardsSet.add(tx.card);
            if (tx.month) monthsSet.add(tx.month);
            if (tx.category && !(activeTab === 'credit' && tx.is_payment)) {
                categoriesSet.add(tx.category);
            }
            if (tx.date) {
                const dateOnly = String(tx.date).substring(0, 10);
                if (!minDate || dateOnly < minDate) minDate = dateOnly;
                if (!maxDate || dateOnly > maxDate) maxDate = dateOnly;
            }
        }

        const monthsSorted = Array.from(monthsSet).sort();
        const months = monthsSorted.map(function (m) {
            return { value: m, label: formatMonthLabel(m) };
        });

        return {
            cards: Array.from(cardsSet).sort(),
            months: months,
            monthValues: monthsSorted,
            financialYears: getUniqueFinancialYears(tabTransactions),
            categories: Array.from(categoriesSet).sort(),
            minDate: minDate,
            maxDate: maxDate
        };
    }

    function filterTransactions(allTransactions, filters) {
        const activeTab = (filters && filters.activeTab) || 'credit';
        const selectedCard = (filters && filters.card) || 'ALL';
        const selectedMonth = (filters && filters.month) || 'ALL';
        const startVal = (filters && filters.startDate) || '';
        const endVal = (filters && filters.endDate) || '';
        const selectedCategory = (filters && filters.category) || 'ALL';
        const selectedOutlier = (filters && filters.outlier) || 'ALL';
        const searchQuery = String((filters && filters.searchQuery) || '').trim().toLowerCase();

        const outlierThreshold = selectedOutlier !== 'ALL' ? parseFloat(selectedOutlier) : null;
        const fyBounds = selectedMonth.startsWith('FY-') ? getFYBounds(selectedMonth) : null;

        return allTransactions.filter(function (tx) {
            if ((tx.account_type || 'credit') !== activeTab) return false;
            if (selectedCard !== 'ALL' && tx.card !== selectedCard) return false;

            const txDateOnly = tx.date ? String(tx.date).substring(0, 10) : '';
            if (selectedMonth === 'CUSTOM') {
                if (startVal && txDateOnly < startVal) return false;
                if (endVal && txDateOnly > endVal) return false;
            } else if (fyBounds) {
                if (txDateOnly < fyBounds.start || txDateOnly > fyBounds.end) return false;
            } else if (selectedMonth !== 'ALL') {
                if (tx.month !== selectedMonth) return false;
            }

            if (activeTab === 'bank') {
                if (selectedCategory !== 'ALL' && tx.category !== selectedCategory) return false;
            } else {
                if (selectedCategory === 'ALL') {
                    if (tx.is_payment) return false;
                } else if (selectedCategory === 'Payment') {
                    if (!tx.is_payment) return false;
                } else if (tx.category !== selectedCategory) {
                    return false;
                }
            }

            if (outlierThreshold !== null && !Number.isNaN(outlierThreshold)) {
                if ((activeTab === 'bank' || !tx.is_payment) && Math.abs(Number(tx.amount) || 0) > outlierThreshold) {
                    return false;
                }
            }

            if (searchQuery) {
                const haystack = [
                    tx.description || '',
                    tx.merchant || '',
                    tx.counterparty || '',
                    tx.category || '',
                    tx.card || '',
                    formatToDMY(tx.date)
                ].join(' ').toLowerCase();
                if (!haystack.includes(searchQuery)) return false;
            }

            return true;
        });
    }

    function sortTransactions(txs, colIndex, asc) {
        const factor = asc ? 1 : -1;
        return txs.slice().sort(function (a, b) {
            let valA;
            let valB;
            if (colIndex === 0) {
                valA = String(a.date || '');
                valB = String(b.date || '');
            } else if (colIndex === 1) {
                valA = String(a.category || '').toLowerCase();
                valB = String(b.category || '').toLowerCase();
            } else if (colIndex === 2) {
                valA = String(a.merchant || a.description || '').toLowerCase();
                valB = String(b.merchant || b.description || '').toLowerCase();
            } else if (colIndex === 3) {
                valA = Number(a.points) || 0;
                valB = Number(b.points) || 0;
            } else if (colIndex === 4) {
                valA = Number(a.amount) || 0;
                valB = Number(b.amount) || 0;
            } else if (colIndex === 5) {
                valA = String(a.card || '').toLowerCase();
                valB = String(b.card || '').toLowerCase();
            } else {
                return 0;
            }

            if (valA < valB) return -1 * factor;
            if (valA > valB) return 1 * factor;
            return 0;
        });
    }

    function paginateTransactions(txs, page, pageSize) {
        const totalItems = txs.length;
        if (!pageSize || pageSize <= 0) {
            return {
                items: txs,
                page: 1,
                totalPages: 1,
                totalItems: totalItems,
                startIndex: totalItems > 0 ? 1 : 0,
                endIndex: totalItems
            };
        }
        const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
        const safePage = Math.min(Math.max(1, page || 1), totalPages);
        const startOffset = (safePage - 1) * pageSize;
        const items = txs.slice(startOffset, startOffset + pageSize);
        return {
            items: items,
            page: safePage,
            totalPages: totalPages,
            totalItems: totalItems,
            startIndex: totalItems > 0 ? startOffset + 1 : 0,
            endIndex: startOffset + items.length
        };
    }

    function _csvEscapeCell(value, neutralizeFormula) {
        let text = value === null || value === undefined ? '' : String(value);
        if (neutralizeFormula && /^[=+\-@\t\r]/.test(text)) {
            text = "'" + text;
        }
        if (/[",\r\n]/.test(text)) {
            text = '"' + text.replace(/"/g, '""') + '"';
        }
        return text;
    }

    function transactionsToCsv(txs, activeTab) {
        const isBank = activeTab === 'bank';
        const headers = isBank
            ? ['Date', 'Category', 'Merchant', 'Description', 'Amount', 'Account']
            : ['Date', 'Category', 'Merchant', 'Description', 'Points', 'Amount', 'Card'];
        const lines = [headers.join(',')];

        for (let i = 0; i < txs.length; i++) {
            const tx = txs[i];
            const row = isBank
                ? [
                    _csvEscapeCell(tx.date || '', true),
                    _csvEscapeCell(tx.category || '', true),
                    _csvEscapeCell(tx.merchant || '', true),
                    _csvEscapeCell(tx.description || '', true),
                    String(Number(tx.amount) || 0),
                    _csvEscapeCell(tx.card || '', true)
                ]
                : [
                    _csvEscapeCell(tx.date || '', true),
                    _csvEscapeCell(tx.category || '', true),
                    _csvEscapeCell(tx.merchant || '', true),
                    _csvEscapeCell(tx.description || '', true),
                    String(Number(tx.points) || 0),
                    String(Number(tx.amount) || 0),
                    _csvEscapeCell(tx.card || '', true)
                ];
            lines.push(row.join(','));
        }
        return lines.join('\r\n');
    }

    function computeCreditKPIs(filtered) {
        let totalDebited = 0.0;
        let totalCredited = 0.0;
        let totalPoints = 0;
        let paymentCredited = 0.0;
        const activeMonths = new Set();

        for (let i = 0; i < filtered.length; i++) {
            const tx = filtered[i];
            const amt = Number(tx.amount) || 0.0;
            const pts = Number(tx.points) || 0;
            if (tx.is_payment) {
                paymentCredited += amt;
            } else {
                totalPoints += pts;
                if (tx.month) {
                    activeMonths.add(tx.month);
                }
                if (amt < 0) {
                    totalDebited += Math.abs(amt);
                } else {
                    totalCredited += amt;
                }
            }
        }

        const netSpend = totalDebited - totalCredited;
        const activeMonthCount = activeMonths.size || 1;
        const avgMonthlySpend = netSpend / activeMonthCount;

        return {
            netSpend: netSpend,
            avgMonthlySpend: avgMonthlySpend,
            totalPoints: totalPoints,
            totalDebited: totalDebited,
            totalCredited: totalCredited,
            paymentCredited: paymentCredited,
            activeMonthCount: activeMonthCount
        };
    }

    function computeBankKPIs(filtered) {
        let totalInflow = 0.0;
        let totalOutflow = 0.0;

        for (let i = 0; i < filtered.length; i++) {
            const tx = filtered[i];
            const amt = Number(tx.amount) || 0.0;
            if (amt > 0) {
                totalInflow += amt;
            } else {
                totalOutflow += Math.abs(amt);
            }
        }

        const netSavings = totalInflow - totalOutflow;
        const savingsRate = totalInflow > 0 ? (netSavings / totalInflow) * 100.0 : 0.0;

        return {
            totalInflow: totalInflow,
            totalOutflow: totalOutflow,
            netSavings: netSavings,
            savingsRate: savingsRate
        };
    }

    function parseUtcDayTimestamp(dateStr) {
        if (!dateStr) return null;
        const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(dateStr).trim());
        if (!m) return null;
        const year = Number(m[1]);
        const month = Number(m[2]);
        const day = Number(m[3]);
        const ts = Date.UTC(year, month - 1, day);
        const dt = new Date(ts);
        if (dt.getUTCFullYear() !== year || dt.getUTCMonth() !== month - 1 || dt.getUTCDate() !== day) {
            return null;
        }
        return { ts: ts, monthKey: m[1] + '-' + m[2], iso: m[1] + '-' + m[2] + '-' + m[3] };
    }

    function detectRecurringTransactions(transactions, activeTab) {
        if (!Array.isArray(transactions) || transactions.length === 0) {
            return { items: [], totalMonthly: 0 };
        }

        const groups = {};
        for (let i = 0; i < transactions.length; i++) {
            const tx = transactions[i];
            if (!tx) continue;
            const amount = Number(tx.amount);
            if (!Number.isFinite(amount) || amount >= 0) continue;
            if (activeTab === 'credit' && tx.is_payment) continue;

            const parsedDate = parseUtcDayTimestamp(tx.date);
            if (!parsedDate) continue;

            const rawName = String(tx.merchant || tx.description || '').trim();
            if (!rawName) continue;
            const normKey = rawName.toUpperCase().replace(/\s+/g, ' ');
            if (normKey === 'UNKNOWN') continue;

            if (!groups[normKey]) {
                groups[normKey] = [];
            }
            groups[normKey].push({
                ts: parsedDate.ts,
                monthKey: parsedDate.monthKey,
                iso: parsedDate.iso,
                absAmount: Math.abs(amount),
                displayName: rawName,
                category: String(tx.category || 'Uncategorized')
            });
        }

        const items = [];
        const keys = Object.keys(groups);
        for (let k = 0; k < keys.length; k++) {
            const entries = groups[keys[k]];
            const distinctMonths = {};
            for (let i = 0; i < entries.length; i++) {
                distinctMonths[entries[i].monthKey] = true;
            }
            if (Object.keys(distinctMonths).length < 3) continue;

            entries.sort((a, b) => a.ts - b.ts);

            const gaps = [];
            for (let i = 1; i < entries.length; i++) {
                const diffDays = (entries[i].ts - entries[i - 1].ts) / 86400000;
                if (diffDays > 0) {
                    gaps.push(diffDays);
                }
            }
            if (gaps.length < 2) continue;

            gaps.sort((a, b) => a - b);
            const midGapIdx = Math.floor(gaps.length / 2);
            const medianGap = gaps.length % 2 === 1
                ? gaps[midGapIdx]
                : (gaps[midGapIdx - 1] + gaps[midGapIdx]) / 2;
            if (medianGap < 20 || medianGap > 40) continue;

            const amounts = entries.map(e => e.absAmount);
            let sumAmt = 0;
            for (let i = 0; i < amounts.length; i++) {
                sumAmt += amounts[i];
            }
            const meanAmt = sumAmt / amounts.length;
            if (meanAmt <= 0) continue;

            let sqDiffSum = 0;
            for (let i = 0; i < amounts.length; i++) {
                const diff = amounts[i] - meanAmt;
                sqDiffSum += diff * diff;
            }
            const stdDev = Math.sqrt(sqDiffSum / amounts.length);
            const cv = stdDev / meanAmt;

            const sortedAmts = amounts.slice().sort((a, b) => a - b);
            const midAmtIdx = Math.floor(sortedAmts.length / 2);
            const medianAmt = sortedAmts.length % 2 === 1
                ? sortedAmts[midAmtIdx]
                : (sortedAmts[midAmtIdx - 1] + sortedAmts[midAmtIdx]) / 2;

            let maxDevFromMedian = 0;
            if (medianAmt > 0) {
                for (let i = 0; i < amounts.length; i++) {
                    const rel = Math.abs(amounts[i] - medianAmt) / medianAmt;
                    if (rel > maxDevFromMedian) maxDevFromMedian = rel;
                }
            } else {
                maxDevFromMedian = Infinity;
            }

            if (cv > 0.15 && maxDevFromMedian > 0.15) continue;

            const latest = entries[entries.length - 1];
            items.push({
                merchant: latest.displayName,
                category: latest.category,
                avgAmount: meanAmt,
                occurrences: entries.length,
                lastDate: latest.iso
            });
        }

        items.sort((a, b) => {
            if (b.avgAmount !== a.avgAmount) return b.avgAmount - a.avgAmount;
            return a.merchant.localeCompare(b.merchant);
        });

        let totalMonthly = 0;
        for (let i = 0; i < items.length; i++) {
            totalMonthly += items[i].avgAmount;
        }

        return {
            items: items,
            totalMonthly: totalMonthly
        };
    }

    function computeBudgetStatus(transactions, budgets, activeTab, activeMonthCount) {
        if (!budgets || typeof budgets !== 'object' || Array.isArray(budgets)) {
            return [];
        }

        const monthMult = Math.max(Number(activeMonthCount) || 1, 1);
        const spentByCat = {};

        if (Array.isArray(transactions)) {
            for (let i = 0; i < transactions.length; i++) {
                const tx = transactions[i];
                if (!tx) continue;
                const amount = Number(tx.amount);
                if (!Number.isFinite(amount) || amount >= 0) continue;
                if (activeTab === 'credit' && tx.is_payment) continue;

                const cat = String(tx.category || 'Uncategorized');
                spentByCat[cat] = (spentByCat[cat] || 0) + Math.abs(amount);
            }
        }

        const results = [];
        const categories = Object.keys(budgets);
        for (let i = 0; i < categories.length; i++) {
            const category = categories[i];
            const monthlyLimit = Number(budgets[category]);
            if (!Number.isFinite(monthlyLimit) || monthlyLimit <= 0) continue;

            const limit = monthlyLimit * monthMult;
            const spent = spentByCat[category] || 0;
            const pct = limit > 0 ? (spent / limit) * 100 : 0;
            const remaining = limit - spent;
            const status = pct > 100 ? 'exceeded' : (pct >= 80 ? 'warning' : 'ok');

            results.push({
                category: category,
                spent: spent,
                limit: limit,
                pct: pct,
                remaining: remaining,
                status: status
            });
        }

        results.sort((a, b) => {
            if (b.pct !== a.pct) return b.pct - a.pct;
            if (b.spent !== a.spent) return b.spent - a.spent;
            return a.category.localeCompare(b.category);
        });

        return results;
    }

    return {
        escapeHtml: escapeHtml,
        sanitizeInsightHtml: sanitizeInsightHtml,
        sanitizeCssSlug: sanitizeCssSlug,
        getIndianFY: getIndianFY,
        getUniqueFinancialYears: getUniqueFinancialYears,
        getFYBounds: getFYBounds,
        formatToDMY: formatToDMY,
        formatMonthLabel: formatMonthLabel,
        getTabFilterOptions: getTabFilterOptions,
        filterTransactions: filterTransactions,
        sortTransactions: sortTransactions,
        paginateTransactions: paginateTransactions,
        transactionsToCsv: transactionsToCsv,
        computeCreditKPIs: computeCreditKPIs,
        computeBankKPIs: computeBankKPIs,
        detectRecurringTransactions: detectRecurringTransactions,
        computeBudgetStatus: computeBudgetStatus
    };
});
