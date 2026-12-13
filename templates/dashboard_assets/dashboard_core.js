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

    return {
        escapeHtml: escapeHtml,
        sanitizeInsightHtml: sanitizeInsightHtml,
        sanitizeCssSlug: sanitizeCssSlug,
        computeCreditKPIs: computeCreditKPIs,
        computeBankKPIs: computeBankKPIs
    };
});
