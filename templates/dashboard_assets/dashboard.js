(function () {
    'use strict';

    let allTransactions = [];
    let geminiInsights = null;
    let geminiInsightsByTab = null;
    let budgetsConfig = {};
    let activeInsightMode = 'gemini';

    let activeTab = 'credit';
    let hasCreditCards = false;
    let hasBankAccounts = false;

    // Chart references
    let trendChart, categoryChart, dayOfWeekChart, merchantChart, inflowChart;

    // Table state
    let currentSortCol = 0;
    let currentSortAsc = false;
    let currentPage = 1;
    let pageSize = 100;
    let lastFiltered = [];
    let lastSorted = [];
    let lastTotalPoints = 0;

    let searchDebounceTimer = null;

    function getActiveTabInsights() {
        if (geminiInsightsByTab && Array.isArray(geminiInsightsByTab[activeTab]) && geminiInsightsByTab[activeTab].length > 0) {
            return geminiInsightsByTab[activeTab];
        }
        if (Array.isArray(geminiInsights) && geminiInsights.length > 0) {
            return geminiInsights;
        }
        return [];
    }

    function syncInsightToggleVisibility() {
        const toggleContainer = document.getElementById('insightToggleContainer');
        const activeInsights = getActiveTabInsights();
        if (activeInsights.length > 0) {
            toggleContainer.style.display = 'flex';
            if (!activeInsightMode) activeInsightMode = 'gemini';
        } else {
            toggleContainer.style.display = 'none';
            activeInsightMode = 'rules';
        }
        document.getElementById('btnToggleGemini').classList.toggle('active', activeInsightMode === 'gemini');
        document.getElementById('btnToggleRules').classList.toggle('active', activeInsightMode === 'rules');
    }

    window.addEventListener('DOMContentLoaded', () => {
        fetch('dashboard_data.json')
            .then(response => {
                if (!response.ok) {
                    throw new Error(`HTTP status ${response.status}`);
                }
                return response.json();
            })
            .then(data => {
                allTransactions = Array.isArray(data.transactions) ? data.transactions : [];
                geminiInsights = data.gemini_insights || null;
                geminiInsightsByTab = data.gemini_insights_by_tab || null;
                budgetsConfig = (data.budgets && typeof data.budgets === 'object') ? data.budgets : {};

                hasCreditCards = allTransactions.some(tx => (tx.account_type || 'credit') === 'credit');
                hasBankAccounts = allTransactions.some(tx => tx.account_type === 'bank');

                const tabsContainer = document.getElementById('dashboardTabs');
                if (hasCreditCards && hasBankAccounts) {
                    tabsContainer.style.display = 'flex';
                    activeTab = 'credit';
                } else if (hasBankAccounts) {
                    tabsContainer.style.display = 'none';
                    activeTab = 'bank';
                } else {
                    tabsContainer.style.display = 'none';
                    activeTab = 'credit';
                }

                document.getElementById('btnCreditTab').classList.toggle('active', activeTab === 'credit');
                document.getElementById('btnBankTab').classList.toggle('active', activeTab === 'bank');
                switchTabStyle(activeTab);

                if (getActiveTabInsights().length > 0) {
                    activeInsightMode = 'gemini';
                } else {
                    activeInsightMode = 'rules';
                }
                syncInsightToggleVisibility();

                if (data.generated_at) {
                    document.getElementById('generationTime').textContent = `Generated: ${data.generated_at}`;
                }

                populateFilters();
                updateSortIndicators();
                updateDashboard();

                document.getElementById('searchInput').addEventListener('input', () => {
                    if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
                    searchDebounceTimer = setTimeout(() => {
                        currentPage = 1;
                        updateDashboard();
                    }, 150);
                });

                document.getElementById('cardFilter').addEventListener('change', () => {
                    currentPage = 1;
                    updateDashboard();
                });

                document.getElementById('monthFilter').addEventListener('change', (e) => {
                    const customRange = document.getElementById('customDateRange');
                    if (e.target.value === 'CUSTOM') {
                        customRange.style.display = 'flex';
                        const opts = FinSightCore.getTabFilterOptions(allTransactions, activeTab);
                        if (opts.minDate && opts.maxDate) {
                            document.getElementById('startDate').value = opts.minDate;
                            document.getElementById('endDate').value = opts.maxDate;
                        }
                    } else {
                        customRange.style.display = 'none';
                    }
                    currentPage = 1;
                    updateDashboard();
                });

                document.getElementById('startDate').addEventListener('change', () => {
                    currentPage = 1;
                    updateDashboard();
                });
                document.getElementById('endDate').addEventListener('change', () => {
                    currentPage = 1;
                    updateDashboard();
                });
                document.getElementById('categoryFilter').addEventListener('change', () => {
                    currentPage = 1;
                    updateDashboard();
                });
                document.getElementById('outlierFilter').addEventListener('change', () => {
                    currentPage = 1;
                    updateDashboard();
                });

                document.getElementById('resetFiltersBtn').addEventListener('click', resetFilters);
                document.getElementById('exportCsvBtn').addEventListener('click', exportFilteredCsv);
                document.getElementById('btnPrevPage').addEventListener('click', () => changePage(-1));
                document.getElementById('btnNextPage').addEventListener('click', () => changePage(1));
                document.getElementById('btnToggleShowAll').addEventListener('click', toggleShowAll);
            })
            .catch(err => {
                console.error('Failed to load dashboard data:', err);
                showErrorOverlay(err);
            });
    });

    function showErrorOverlay(error) {
        const overlay = document.createElement('div');
        overlay.id = 'errorOverlay';
        overlay.style.position = 'fixed';
        overlay.style.top = '0';
        overlay.style.left = '0';
        overlay.style.width = '100%';
        overlay.style.height = '100%';
        overlay.style.backgroundColor = 'rgba(9, 13, 22, 0.9)';
        overlay.style.backdropFilter = 'blur(8px)';
        overlay.style.zIndex = '9999';
        overlay.style.display = 'flex';
        overlay.style.alignItems = 'center';
        overlay.style.justifyContent = 'center';
        overlay.style.padding = '2rem';

        overlay.innerHTML = `
            <div style="background: var(--glass-card); border: 1px solid var(--accent-rose); border-radius: 16px; padding: 2.5rem; max-width: 600px; width: 100%; box-shadow: 0 20px 40px rgba(0, 0, 0, 0.5); text-align: left; line-height: 1.6;">
                <h2 style="color: var(--accent-rose); font-size: 1.8rem; margin-bottom: 1rem; display: flex; align-items: center; gap: 0.75rem; font-weight: 700;">
                    ⚠️ Load Restriction
                </h2>
                <p style="color: var(--text-primary); margin-bottom: 1.25rem; font-size: 1.05rem;">
                    Unable to load <code>dashboard_data.json</code> automatically.
                </p>
                <div id="errorDetailsBox" style="background: rgba(0, 0, 0, 0.2); border-radius: 8px; padding: 1rem; border: 1px solid var(--glass-border); margin-bottom: 1.5rem; font-family: monospace; font-size: 0.85rem; color: var(--text-secondary); word-break: break-all;"></div>
                <p style="color: var(--text-secondary); margin-bottom: 1.25rem;">
                    Modern web browsers block local file fetching (CORS policy) when opening HTML pages directly using the <code>file://</code> protocol.
                </p>
                <h3 style="color: var(--text-primary); font-size: 1.1rem; margin-bottom: 0.75rem; font-weight: 600;">
                    How to view your dashboard:
                </h3>
                <ol style="color: var(--text-secondary); padding-left: 1.25rem; margin-bottom: 1.5rem; display: flex; flex-direction: column; gap: 0.75rem; font-size: 0.95rem;">
                    <li><strong>Option 1 (Recommended):</strong> Run the generator script:
                        <div style="background: rgba(0, 0, 0, 0.3); padding: 0.5rem 0.75rem; border-radius: 6px; font-family: monospace; color: var(--accent-indigo); margin-top: 0.35rem; border: 1px solid rgba(255,255,255,0.03);">finsight-dashboard --csv transactions.csv</div>
                        The script will automatically launch a secure local web server and open the browser for you!
                    </li>
                    <li><strong>Option 2:</strong> Manually run a local server in this folder:
                        <div style="background: rgba(0, 0, 0, 0.3); padding: 0.5rem 0.75rem; border-radius: 6px; font-family: monospace; color: var(--accent-indigo); margin-top: 0.35rem; border: 1px solid rgba(255,255,255,0.03);">python3 -m http.server 8000 --bind 127.0.0.1</div>
                        Then visit <a href="http://127.0.0.1:8000/dashboard.html" target="_blank" style="color: var(--accent-indigo); text-decoration: underline; font-weight: 500;">http://127.0.0.1:8000/dashboard.html</a> in your browser.
                    </li>
                </ol>
                <div style="text-align: right;">
                    <button id="btnDismissError" style="background: linear-gradient(135deg, var(--accent-indigo), var(--accent-purple)); border: none; color: white; padding: 0.75rem 1.5rem; border-radius: 8px; font-family: inherit; font-weight: 600; cursor: pointer; transition: opacity 0.2s; outline: none;">
                        Dismiss
                    </button>
                </div>
            </div>
        `;
        const detailsBox = overlay.querySelector('#errorDetailsBox');
        if (detailsBox) {
            const msg = error && error.message ? error.message : String(error || 'Unknown error');
            detailsBox.textContent = 'Error details: ' + msg;
        }
        const dismissBtn = overlay.querySelector('#btnDismissError');
        if (dismissBtn) {
            dismissBtn.addEventListener('click', () => overlay.remove());
        }
        document.body.appendChild(overlay);
    }

    function switchTab(tab) {
        if (activeTab === tab) return;
        activeTab = tab;
        currentPage = 1;

        document.getElementById('btnCreditTab').classList.toggle('active', tab === 'credit');
        document.getElementById('btnBankTab').classList.toggle('active', tab === 'bank');

        switchTabStyle(tab);

        document.getElementById('cardFilter').value = 'ALL';
        document.getElementById('categoryFilter').value = 'ALL';

        const prevTimeRange = document.getElementById('monthFilter').value;
        const prevStartVal = document.getElementById('startDate').value;
        const prevEndVal = document.getElementById('endDate').value;

        populateFilters();

        const monthFilter = document.getElementById('monthFilter');
        if ([...monthFilter.options].some(opt => opt.value === prevTimeRange)) {
            monthFilter.value = prevTimeRange;
        } else {
            monthFilter.value = 'ALL';
        }

        const customRange = document.getElementById('customDateRange');
        if (monthFilter.value === 'CUSTOM') {
            customRange.style.display = 'flex';
            document.getElementById('startDate').value = prevStartVal;
            document.getElementById('endDate').value = prevEndVal;
        } else {
            customRange.style.display = 'none';
        }

        syncInsightToggleVisibility();
        updateDashboard();
    }

    function switchTabStyle(tab) {
        const pointsHeader = document.querySelector('#txTable th:nth-child(4)');
        const pointsFooter = document.getElementById('totalPoints');

        if (tab === 'bank') {
            if (pointsHeader) pointsHeader.style.display = 'none';
            if (pointsFooter) pointsFooter.style.display = 'none';
        } else {
            if (pointsHeader) pointsHeader.style.display = '';
            if (pointsFooter) pointsFooter.style.display = '';
        }
    }

    function populateFilters() {
        const opts = FinSightCore.getTabFilterOptions(allTransactions, activeTab);

        const cardFilter = document.getElementById('cardFilter');
        cardFilter.innerHTML = '';
        const allCardsOpt = document.createElement('option');
        allCardsOpt.value = 'ALL';
        allCardsOpt.textContent = `All ${activeTab === 'bank' ? 'Accounts' : 'Cards'}`;
        cardFilter.appendChild(allCardsOpt);
        opts.cards.forEach(card => {
            const opt = document.createElement('option');
            opt.value = card;
            opt.textContent = card;
            cardFilter.appendChild(opt);
        });

        document.getElementById('totalCardsAnalyzed').textContent =
            `Analyzed ${activeTab === 'bank' ? 'Accounts' : 'Cards'}: ${opts.cards.length} (${opts.months.length} months)`;

        const monthFilter = document.getElementById('monthFilter');
        monthFilter.innerHTML = '';
        const allTimeOpt = document.createElement('option');
        allTimeOpt.value = 'ALL';
        allTimeOpt.textContent = 'All Time';
        monthFilter.appendChild(allTimeOpt);

        const customOpt = document.createElement('option');
        customOpt.value = 'CUSTOM';
        customOpt.textContent = 'Custom Range...';
        monthFilter.appendChild(customOpt);

        if (opts.financialYears.length > 0) {
            const fyGroup = document.createElement('optgroup');
            fyGroup.label = 'Financial Years (India)';
            opts.financialYears.forEach(fy => {
                const opt = document.createElement('option');
                opt.value = fy.value;
                opt.textContent = fy.label;
                fyGroup.appendChild(opt);
            });
            monthFilter.appendChild(fyGroup);
        }

        if (opts.months.length > 0) {
            const monthGroup = document.createElement('optgroup');
            monthGroup.label = 'Monthly Splits';
            opts.months.forEach(m => {
                const opt = document.createElement('option');
                opt.value = m.value;
                opt.textContent = m.label;
                monthGroup.appendChild(opt);
            });
            monthFilter.appendChild(monthGroup);
        }

        const categoryFilter = document.getElementById('categoryFilter');
        categoryFilter.innerHTML = '';
        const allCatOpt = document.createElement('option');
        allCatOpt.value = 'ALL';
        allCatOpt.textContent = 'All Categories';
        categoryFilter.appendChild(allCatOpt);

        if (activeTab === 'credit') {
            const payOpt = document.createElement('option');
            payOpt.value = 'Payment';
            payOpt.textContent = 'Payments';
            categoryFilter.appendChild(payOpt);
        }

        opts.categories.forEach(cat => {
            const opt = document.createElement('option');
            opt.value = cat;
            opt.textContent = cat;
            categoryFilter.appendChild(opt);
        });
    }

    function resetFilters() {
        document.getElementById('searchInput').value = '';
        document.getElementById('cardFilter').value = 'ALL';
        document.getElementById('monthFilter').value = 'ALL';
        document.getElementById('customDateRange').style.display = 'none';
        document.getElementById('startDate').value = '';
        document.getElementById('endDate').value = '';
        document.getElementById('categoryFilter').value = 'ALL';
        document.getElementById('outlierFilter').value = 'ALL';
        currentPage = 1;
        updateDashboard();
    }

    function updateDashboard() {
        const selectedCard = document.getElementById('cardFilter').value;
        const selectedMonth = document.getElementById('monthFilter').value;
        const selectedCategory = document.getElementById('categoryFilter').value;
        const selectedOutlier = document.getElementById('outlierFilter').value;
        const searchQuery = document.getElementById('searchInput').value;
        const startDate = document.getElementById('startDate').value;
        const endDate = document.getElementById('endDate').value;

        const filtered = FinSightCore.filterTransactions(allTransactions, {
            activeTab: activeTab,
            card: selectedCard,
            month: selectedMonth,
            startDate: startDate,
            endDate: endDate,
            category: selectedCategory,
            outlier: selectedOutlier,
            searchQuery: searchQuery
        });

        const creditKpis = FinSightCore.computeCreditKPIs(filtered);
        const bankKpis = FinSightCore.computeBankKPIs(filtered);

        lastFiltered = filtered;
        lastTotalPoints = creditKpis.totalPoints;

        const metricCards = document.querySelectorAll('.metric-card');

        if (activeTab === 'bank') {
            const { totalInflow, totalOutflow, netSavings, savingsRate } = bankKpis;

            metricCards[0].querySelector('.metric-label').textContent = 'Total Outflow (Debits)';
            const outflowDiv = document.getElementById('kpiNetSpending');
            outflowDiv.textContent = '₹ ' + totalOutflow.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            outflowDiv.style.color = '';
            metricCards[0].querySelector('.metric-subtext').textContent = 'Outgoing spends & transfers';

            metricCards[1].querySelector('.metric-label').textContent = 'Total Inflow (Credits)';
            const inflowDiv = document.getElementById('kpiMonthlyAvg');
            inflowDiv.textContent = '₹ ' + totalInflow.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            inflowDiv.style.color = '';
            metricCards[1].querySelector('.metric-subtext').textContent = 'Incoming deposits & credits';

            metricCards[2].querySelector('.metric-label').textContent = 'Net Savings / Cash Flow';
            const savingsDiv = document.getElementById('kpiPoints');
            savingsDiv.textContent = (netSavings >= 0 ? '' : '-') + '₹ ' + Math.abs(netSavings).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            savingsDiv.style.color = netSavings >= 0 ? 'var(--accent-emerald)' : 'var(--accent-rose)';
            metricCards[2].querySelector('.metric-subtext').textContent = 'Inflow - Outflow';

            metricCards[3].querySelector('.metric-label').textContent = 'Savings Rate';
            const rateDiv = document.getElementById('kpiTransactions');
            rateDiv.textContent = (totalInflow > 0 ? savingsRate.toFixed(1) : '0.0') + '%';
            rateDiv.style.color = netSavings >= 0 ? 'var(--accent-indigo)' : 'var(--accent-rose)';
            metricCards[3].querySelector('.metric-subtext').textContent = 'Percentage of income saved';

            document.getElementById('titleChartTrend').textContent = 'Monthly Cash Flow Trend (Inflow vs Outflow)';
            document.getElementById('titleChartCategory').textContent = 'Outflow by Category';
            document.getElementById('titleChartDay').textContent = 'Outflow by Day of the Week';
            document.getElementById('titleChartMerchant').textContent = 'Top Outflow Channels / Merchants';
        } else {
            const { netSpend, avgMonthlySpend, totalPoints } = creditKpis;

            metricCards[0].querySelector('.metric-label').textContent = 'Net Spending';
            const netSpendDiv = document.getElementById('kpiNetSpending');
            if (netSpend < 0) {
                netSpendDiv.textContent = '-₹ ' + Math.abs(netSpend).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                netSpendDiv.style.color = 'var(--accent-emerald)';
                metricCards[0].querySelector('.metric-subtext').textContent = 'Net Credit (Refunds > Debits)';
            } else {
                netSpendDiv.textContent = '₹ ' + netSpend.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                netSpendDiv.style.color = '';
                metricCards[0].querySelector('.metric-subtext').textContent = 'Total Debits - Refunds';
            }

            metricCards[1].querySelector('.metric-label').textContent = 'Monthly Average';
            const avgDiv = document.getElementById('kpiMonthlyAvg');
            if (avgMonthlySpend < 0) {
                avgDiv.textContent = '-₹ ' + Math.abs(avgMonthlySpend).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                avgDiv.style.color = 'var(--accent-emerald)';
            } else {
                avgDiv.textContent = '₹ ' + avgMonthlySpend.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                avgDiv.style.color = '';
            }
            metricCards[1].querySelector('.metric-subtext').textContent = 'Per active month';

            metricCards[2].querySelector('.metric-label').textContent = 'Total Points Earned';
            const pointsDiv = document.getElementById('kpiPoints');
            pointsDiv.textContent = totalPoints.toLocaleString('en-IN');
            pointsDiv.style.color = 'var(--accent-amber)';
            metricCards[2].querySelector('.metric-subtext').textContent = 'Reward / Neu / AP Points';

            metricCards[3].querySelector('.metric-label').textContent = 'Total Transactions';
            const txsDiv = document.getElementById('kpiTransactions');
            txsDiv.textContent = filtered.length.toLocaleString('en-IN');
            txsDiv.style.color = 'var(--accent-purple)';
            metricCards[3].querySelector('.metric-subtext').textContent = 'Items processed';

            document.getElementById('titleChartTrend').textContent = 'Monthly Net Spending Trend';
            document.getElementById('titleChartCategory').textContent = 'Spending by Category';
            document.getElementById('titleChartDay').textContent = 'Spending by Day of the Week';
            document.getElementById('titleChartMerchant').textContent = 'Top 10 Merchants / Establishments';
        }

        renderTable();

        const tabOpts = FinSightCore.getTabFilterOptions(allTransactions, activeTab);
        let coveredMonths = tabOpts.monthValues;
        if (selectedMonth === 'CUSTOM') {
            const startMonth = startDate ? startDate.substring(0, 7) : '';
            const endMonth = endDate ? endDate.substring(0, 7) : '';
            coveredMonths = tabOpts.monthValues.filter(m => {
                if (startMonth && m < startMonth) return false;
                if (endMonth && m > endMonth) return false;
                return true;
            });
        } else if (selectedMonth.startsWith('FY-')) {
            const bounds = FinSightCore.getFYBounds(selectedMonth);
            const startMonth = bounds.start.substring(0, 7);
            const endMonth = bounds.end.substring(0, 7);
            coveredMonths = tabOpts.monthValues.filter(m => m >= startMonth && m <= endMonth);
        } else if (selectedMonth !== 'ALL') {
            coveredMonths = [selectedMonth];
        }

        renderCharts(filtered, coveredMonths);
        renderInsights(filtered, coveredMonths, creditKpis.totalDebited);
        renderBudgets();
        renderRecurring();
    }

    function renderBudgets() {
        const section = document.getElementById('budgetsSection');
        const container = document.getElementById('budgetsContainer');
        const metaEl = document.getElementById('budgetsHeaderMeta');
        if (!section || !container) return;

        const hasBudgets = budgetsConfig && typeof budgetsConfig === 'object' && Object.keys(budgetsConfig).length > 0;
        if (!hasBudgets || !allTransactions.length) {
            section.style.display = 'none';
            return;
        }

        const selectedCard = document.getElementById('cardFilter').value;
        const selectedMonth = document.getElementById('monthFilter').value;
        const startDate = document.getElementById('startDate').value;
        const endDate = document.getElementById('endDate').value;
        const outlierMode = document.getElementById('outlierFilter').value;
        const activeCategory = document.getElementById('categoryFilter').value;

        const scopedTxs = FinSightCore.filterTransactions(allTransactions, {
            activeTab: activeTab,
            card: selectedCard,
            month: selectedMonth,
            startDate: startDate,
            endDate: endDate,
            outlierMode: outlierMode
        });

        const monthSet = new Set();
        for (let i = 0; i < scopedTxs.length; i++) {
            if (scopedTxs[i].month) monthSet.add(scopedTxs[i].month);
        }
        const activeMonthCount = Math.max(monthSet.size, 1);

        const items = FinSightCore.computeBudgetStatus(scopedTxs, budgetsConfig, activeTab, activeMonthCount);
        if (!items.length) {
            section.style.display = 'none';
            return;
        }

        section.style.display = 'block';
        if (metaEl) {
            metaEl.textContent = activeMonthCount > 1
                ? `Scaled for ${activeMonthCount} active months · Click card to filter`
                : 'Monthly limits · Click card to filter';
        }

        container.textContent = '';
        items.forEach(item => {
            const card = document.createElement('div');
            card.className = 'budget-card';
            if (activeCategory === item.category) {
                card.style.borderColor = 'var(--accent-blue)';
            }
            card.title = 'Click to filter by ' + item.category;
            card.addEventListener('click', () => toggleCategoryFilter(item.category));

            const top = document.createElement('div');
            top.className = 'budget-card-top';

            const catSpan = document.createElement('span');
            catSpan.className = 'budget-category';
            catSpan.textContent = item.category;

            const pctSpan = document.createElement('span');
            pctSpan.className = 'budget-pct ' + item.status;
            pctSpan.textContent = `${item.pct.toFixed(0)}%`;

            top.appendChild(catSpan);
            top.appendChild(pctSpan);

            const track = document.createElement('div');
            track.className = 'budget-progress-track';
            const fill = document.createElement('div');
            fill.className = 'budget-progress-fill ' + item.status;
            fill.style.width = `${Math.min(Math.max(item.pct, 0), 100).toFixed(1)}%`;
            track.appendChild(fill);

            const amounts = document.createElement('div');
            amounts.className = 'budget-amounts';
            const spentSpan = document.createElement('span');
            spentSpan.textContent = `₹${Math.round(item.spent).toLocaleString('en-IN')} / ₹${Math.round(item.limit).toLocaleString('en-IN')}`;
            const remSpan = document.createElement('span');
            remSpan.textContent = item.remaining >= 0
                ? `₹${Math.round(item.remaining).toLocaleString('en-IN')} left`
                : `₹${Math.round(Math.abs(item.remaining)).toLocaleString('en-IN')} over`;

            amounts.appendChild(spentSpan);
            amounts.appendChild(remSpan);

            card.appendChild(top);
            card.appendChild(track);
            card.appendChild(amounts);
            container.appendChild(card);
        });
    }

    function renderRecurring() {
        const section = document.getElementById('recurringSection');
        const container = document.getElementById('recurringContainer');
        const metaEl = document.getElementById('recurringTotalMeta');
        if (!section || !container) return;

        if (!allTransactions.length) {
            section.style.display = 'none';
            return;
        }

        const selectedCard = document.getElementById('cardFilter').value;
        const activeSearch = document.getElementById('searchInput').value.trim().toLowerCase();

        const scopedTxs = FinSightCore.filterTransactions(allTransactions, {
            activeTab: activeTab,
            card: selectedCard
        });

        const result = FinSightCore.detectRecurringTransactions(scopedTxs, activeTab);
        if (!result.items.length) {
            section.style.display = 'none';
            return;
        }

        section.style.display = 'block';
        if (metaEl) {
            metaEl.textContent = `Est. ₹${Math.round(result.totalMonthly).toLocaleString('en-IN')}/mo across ${result.items.length} recurring payee${result.items.length === 1 ? '' : 's'} · Click to filter`;
        }

        container.textContent = '';
        result.items.forEach(item => {
            const card = document.createElement('div');
            card.className = 'recurring-card';
            if (activeSearch && activeSearch === item.merchant.toLowerCase()) {
                card.style.borderColor = 'var(--accent-purple)';
            }
            card.title = 'Click to filter ledger by ' + item.merchant;
            card.addEventListener('click', () => toggleSearchMerchant(item.merchant));

            const merchEl = document.createElement('div');
            merchEl.className = 'recurring-merchant';
            merchEl.textContent = item.merchant;

            const amtEl = document.createElement('div');
            amtEl.className = 'recurring-amount';
            amtEl.textContent = `₹${Math.round(item.avgAmount).toLocaleString('en-IN')}/mo`;

            const subEl = document.createElement('div');
            subEl.className = 'recurring-sub';
            subEl.textContent = `${item.category} · ${item.occurrences} charges · Last ${FinSightCore.formatToDMY(item.lastDate)}`;

            card.appendChild(merchEl);
            card.appendChild(amtEl);
            card.appendChild(subEl);
            container.appendChild(card);
        });
    }

    function updateSortIndicators() {
        const headers = document.querySelectorAll('#txTable thead th');
        const baseLabels = ['Date', 'Category', 'Merchant / Description', 'Points', 'Amount', 'Card/Account'];
        headers.forEach((th, idx) => {
            th.classList.toggle('sort-active', idx === currentSortCol);
            const arrow = idx === currentSortCol ? (currentSortAsc ? ' ↑' : ' ↓') : ' ↕';
            th.textContent = baseLabels[idx] + arrow;
        });
    }

    function renderTable() {
        const tbody = document.getElementById('tableBody');
        tbody.innerHTML = '';

        lastSorted = FinSightCore.sortTransactions(lastFiltered, currentSortCol, currentSortAsc);
        const paged = FinSightCore.paginateTransactions(lastSorted, currentPage, pageSize);
        currentPage = paged.page;

        const frag = document.createDocumentFragment();
        paged.items.forEach(tx => {
            const badgeCls = FinSightCore.sanitizeCssSlug(tx.category);
            const amtCls = tx.amount > 0 ? 'amount-credit' : 'amount-spent';
            const prefix = tx.amount > 0 ? '+' : '';
            const formattedAmt = '₹ ' + prefix + tx.amount.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

            const tr = document.createElement('tr');

            const tdDate = document.createElement('td');
            tdDate.className = 'date-cell';
            tdDate.textContent = FinSightCore.formatToDMY(tx.date);
            tr.appendChild(tdDate);

            const tdCat = document.createElement('td');
            const badge = document.createElement('span');
            badge.className = 'badge badge-' + badgeCls;
            badge.textContent = tx.category;
            tdCat.appendChild(badge);
            tr.appendChild(tdCat);

            const tdDesc = document.createElement('td');
            const merchantText = tx.merchant || tx.description || '';
            const showCounterparty =
                tx.counterparty &&
                tx.counterparty !== tx.merchant &&
                tx.counterparty !== tx.description;
            const primaryLabel = showCounterparty ? `${merchantText} · ${tx.counterparty}` : merchantText;

            const primaryDiv = document.createElement('div');
            primaryDiv.className = 'merchant-primary';
            primaryDiv.textContent = primaryLabel;
            tdDesc.appendChild(primaryDiv);

            if (tx.description && tx.description.toLowerCase() !== primaryLabel.toLowerCase()) {
                const subDiv = document.createElement('div');
                subDiv.className = 'narration-subtext';
                subDiv.textContent = tx.description;
                tdDesc.appendChild(subDiv);
            }
            tr.appendChild(tdDesc);

            const tdPts = document.createElement('td');
            tdPts.setAttribute('data-value', String(tx.points));
            if (activeTab === 'bank') {
                tdPts.style.display = 'none';
            }
            tdPts.textContent = String(tx.points);
            tr.appendChild(tdPts);

            const tdAmt = document.createElement('td');
            tdAmt.className = 'amount-value ' + amtCls;
            tdAmt.setAttribute('data-value', String(tx.amount));
            tdAmt.textContent = formattedAmt;
            tr.appendChild(tdAmt);

            const tdCard = document.createElement('td');
            const cardSpan = document.createElement('span');
            cardSpan.style.fontSize = '0.85rem';
            cardSpan.style.color = 'var(--text-secondary)';
            cardSpan.textContent = tx.card;
            tdCard.appendChild(cardSpan);
            tr.appendChild(tdCard);

            frag.appendChild(tr);
        });
        tbody.appendChild(frag);

        document.getElementById('totalCount').textContent =
            lastFiltered.length + ' transaction' + (lastFiltered.length !== 1 ? 's' : '');
        document.getElementById('totalPoints').textContent = lastTotalPoints.toLocaleString('en-IN');

        const totalAmount = lastFiltered.reduce((sum, tx) => sum + tx.amount, 0.0);
        const totalAmtCell = document.getElementById('totalAmount');
        const prefix = totalAmount > 0 ? '+' : '';
        totalAmtCell.textContent =
            '₹ ' + prefix + totalAmount.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        totalAmtCell.className = totalAmount < 0 ? 'amount-value amount-spent' : 'amount-value amount-credit';

        document.getElementById('paginationInfo').textContent =
            paged.totalItems === 0
                ? 'Showing 0 transactions'
                : `Showing ${paged.startIndex}–${paged.endIndex} of ${paged.totalItems} transactions`;
        document.getElementById('pageIndicator').textContent =
            pageSize === 0 ? 'All rows' : `Page ${paged.page} of ${paged.totalPages}`;
        document.getElementById('btnPrevPage').disabled = pageSize === 0 || paged.page <= 1;
        document.getElementById('btnNextPage').disabled = pageSize === 0 || paged.page >= paged.totalPages;
        document.getElementById('btnToggleShowAll').textContent =
            pageSize === 0 ? 'Paginate (100/page)' : 'Show All';
    }

    function sortTable(colIndex) {
        if (currentSortCol === colIndex) {
            currentSortAsc = !currentSortAsc;
        } else {
            currentSortCol = colIndex;
            currentSortAsc = true;
        }
        currentPage = 1;
        updateSortIndicators();
        renderTable();
    }

    function changePage(delta) {
        currentPage = Math.max(1, currentPage + delta);
        renderTable();
    }

    function toggleShowAll() {
        pageSize = pageSize === 0 ? 100 : 0;
        currentPage = 1;
        renderTable();
    }

    function exportFilteredCsv() {
        const csvText = FinSightCore.transactionsToCsv(lastSorted, activeTab);
        const blob = new Blob([csvText], { type: 'text/csv;charset=utf-8;' });
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `finsight-${activeTab}-transactions.csv`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
    }

    function toggleMonthFilter(monthVal) {
        const monthFilter = document.getElementById('monthFilter');
        const customRange = document.getElementById('customDateRange');
        if (monthFilter.value === monthVal) {
            monthFilter.value = 'ALL';
        } else if ([...monthFilter.options].some(opt => opt.value === monthVal)) {
            monthFilter.value = monthVal;
        }
        customRange.style.display = 'none';
        currentPage = 1;
        updateDashboard();
    }

    function toggleCategoryFilter(categoryVal) {
        const categoryFilter = document.getElementById('categoryFilter');
        if (categoryFilter.value === categoryVal) {
            categoryFilter.value = 'ALL';
        } else if ([...categoryFilter.options].some(opt => opt.value === categoryVal)) {
            categoryFilter.value = categoryVal;
        }
        currentPage = 1;
        updateDashboard();
    }

    function toggleSearchMerchant(merchantName) {
        const searchInput = document.getElementById('searchInput');
        if (searchInput.value.trim().toLowerCase() === String(merchantName).toLowerCase()) {
            searchInput.value = '';
        } else {
            searchInput.value = merchantName;
        }
        currentPage = 1;
        updateDashboard();
    }

    function pointerHoverHandler(event, elements) {
        if (event && event.native && event.native.target) {
            event.native.target.style.cursor = elements && elements.length ? 'pointer' : 'default';
        }
    }

    function renderCharts(filtered, monthsList) {
        if (trendChart) trendChart.destroy();
        const trendCtx = document.getElementById('trendChart').getContext('2d');

        if (activeTab === 'bank') {
            const monthlyInflow = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && tx.amount > 0).reduce((sum, tx) => sum + tx.amount, 0.0)
            );
            const monthlyOutflow = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && tx.amount < 0).reduce((sum, tx) => sum + Math.abs(tx.amount), 0.0)
            );

            trendChart = new Chart(trendCtx, {
                type: 'bar',
                data: {
                    labels: monthsList,
                    datasets: [
                        {
                            label: 'Monthly Inflow (Credits)',
                            data: monthlyInflow,
                            backgroundColor: 'rgba(16, 185, 129, 0.75)',
                            borderColor: '#10B981',
                            borderWidth: 1,
                            borderRadius: 4,
                            hoverBackgroundColor: '#10B981'
                        },
                        {
                            label: 'Monthly Outflow (Debits)',
                            data: monthlyOutflow,
                            backgroundColor: 'rgba(239, 68, 68, 0.75)',
                            borderColor: '#EF4444',
                            borderWidth: 1,
                            borderRadius: 4,
                            hoverBackgroundColor: '#EF4444'
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    onHover: pointerHoverHandler,
                    onClick: (_evt, elements) => {
                        if (elements && elements.length > 0) {
                            const m = monthsList[elements[0].index];
                            if (m) toggleMonthFilter(m);
                        }
                    },
                    plugins: {
                        legend: { labels: { color: '#9CA3AF' } },
                        tooltip: {
                            callbacks: {
                                label: context =>
                                    context.dataset.label + ': ₹' + context.parsed.y.toLocaleString('en-IN', { minimumFractionDigits: 2 })
                            }
                        }
                    },
                    scales: {
                        x: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } },
                        y: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } }
                    }
                }
            });
        } else {
            const monthlySpending = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && !tx.is_payment && tx.amount < 0).reduce((sum, tx) => sum + Math.abs(tx.amount), 0.0)
            );
            const monthlyCredits = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && !tx.is_payment && tx.amount > 0).reduce((sum, tx) => sum + tx.amount, 0.0)
            );

            const gradientIndigo = trendCtx.createLinearGradient(0, 0, 0, 300);
            gradientIndigo.addColorStop(0, 'rgba(99, 102, 241, 0.4)');
            gradientIndigo.addColorStop(1, 'rgba(99, 102, 241, 0.0)');

            trendChart = new Chart(trendCtx, {
                type: 'line',
                data: {
                    labels: monthsList,
                    datasets: [
                        {
                            label: 'Gross Debits (Spend)',
                            data: monthlySpending,
                            borderColor: '#6366F1',
                            borderWidth: 3,
                            pointBackgroundColor: '#6366F1',
                            pointHoverRadius: 7,
                            tension: 0.35,
                            fill: true,
                            backgroundColor: gradientIndigo
                        },
                        {
                            label: 'Credits / Refunds',
                            data: monthlyCredits,
                            borderColor: '#10B981',
                            borderWidth: 2,
                            borderDash: [5, 5],
                            pointBackgroundColor: '#10B981',
                            tension: 0.35,
                            fill: false
                        }
                    ]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    onHover: pointerHoverHandler,
                    onClick: (_evt, elements) => {
                        if (elements && elements.length > 0) {
                            const m = monthsList[elements[0].index];
                            if (m) toggleMonthFilter(m);
                        }
                    },
                    plugins: {
                        legend: { labels: { color: '#9CA3AF' } },
                        tooltip: {
                            callbacks: {
                                label: context =>
                                    context.dataset.label + ': ₹' + context.parsed.y.toLocaleString('en-IN', { minimumFractionDigits: 2 })
                            }
                        }
                    },
                    scales: {
                        x: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } },
                        y: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } }
                    }
                }
            });
        }

        const includeOutflowTx = tx => (activeTab === 'bank' || !tx.is_payment) && tx.amount < 0;

        // Category Doughnut Chart
        const categoryTotals = {};
        filtered.filter(includeOutflowTx).forEach(tx => {
            categoryTotals[tx.category] = (categoryTotals[tx.category] || 0.0) + Math.abs(tx.amount);
        });
        const sortedCategories = Object.entries(categoryTotals).sort((a, b) => b[1] - a[1]);
        const catLabels = sortedCategories.map(c => c[0]);
        const catValues = sortedCategories.map(c => c[1]);

        if (categoryChart) categoryChart.destroy();
        const categoryCtx = document.getElementById('categoryChart').getContext('2d');
        categoryChart = new Chart(categoryCtx, {
            type: 'doughnut',
            data: {
                labels: catLabels,
                datasets: [{
                    data: catValues,
                    backgroundColor: [
                        '#4F46E5', '#8B5CF6', '#EC4899', '#10B981',
                        '#06B6D4', '#F59E0B', '#EF4444', '#64748B',
                        '#3B82F6', '#14B8A6', '#EC4899', '#A855F7'
                    ],
                    borderWidth: 1,
                    borderColor: 'rgba(9, 13, 22, 0.8)'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                onHover: pointerHoverHandler,
                onClick: (_evt, elements) => {
                    if (elements && elements.length > 0) {
                        const cat = catLabels[elements[0].index];
                        if (cat) toggleCategoryFilter(cat);
                    }
                },
                plugins: {
                    legend: {
                        position: 'right',
                        labels: { color: '#9CA3AF', font: { size: 11 } }
                    },
                    tooltip: {
                        callbacks: {
                            label: context => {
                                const sum = context.dataset.data.reduce((a, b) => a + b, 0);
                                const val = context.parsed;
                                const pct = ((val / sum) * 100).toFixed(1);
                                return context.label + ': ₹' + val.toLocaleString('en-IN') + ' (' + pct + '%)';
                            }
                        }
                    }
                }
            }
        });

        // Day of Week Bar Chart
        const daysOrder = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
        const dayTotals = {};
        filtered.filter(includeOutflowTx).forEach(tx => {
            const dateParts = tx.date.split(' ')[0].split('-');
            const dateObj = new Date(dateParts[0], dateParts[1] - 1, dateParts[2]);
            const dayName = dateObj.toLocaleDateString('en-US', { weekday: 'long' });
            dayTotals[dayName] = (dayTotals[dayName] || 0.0) + Math.abs(tx.amount);
        });
        const daySpending = daysOrder.map(d => dayTotals[d] || 0.0);

        if (dayOfWeekChart) dayOfWeekChart.destroy();
        const dayCtx = document.getElementById('dayOfWeekChart').getContext('2d');
        dayOfWeekChart = new Chart(dayCtx, {
            type: 'bar',
            data: {
                labels: daysOrder,
                datasets: [{
                    label: 'Total Spend',
                    data: daySpending,
                    backgroundColor: 'rgba(139, 92, 246, 0.75)',
                    borderRadius: 6,
                    hoverBackgroundColor: '#8B5CF6'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: context => '₹' + context.parsed.y.toLocaleString('en-IN')
                        }
                    }
                },
                scales: {
                    x: { grid: { display: false }, ticks: { color: '#9CA3AF' } },
                    y: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } }
                }
            }
        });

        // Top Merchants Bar Chart
        const merchantTotals = {};
        filtered.filter(includeOutflowTx).forEach(tx => {
            merchantTotals[tx.merchant] = (merchantTotals[tx.merchant] || 0.0) + Math.abs(tx.amount);
        });
        const sortedMerchants = Object.entries(merchantTotals).sort((a, b) => b[1] - a[1]).slice(0, 10);
        const merchantLabels = sortedMerchants.map(m => m[0]);
        const merchantSpending = sortedMerchants.map(m => m[1]);

        if (merchantChart) merchantChart.destroy();
        const merchantCtx = document.getElementById('merchantChart').getContext('2d');
        merchantChart = new Chart(merchantCtx, {
            type: 'bar',
            data: {
                labels: merchantLabels,
                datasets: [{
                    label: 'Total Spent',
                    data: merchantSpending,
                    backgroundColor: 'rgba(16, 185, 129, 0.75)',
                    borderRadius: 6,
                    hoverBackgroundColor: '#10B981'
                }]
            },
            options: {
                indexAxis: 'y',
                responsive: true,
                maintainAspectRatio: false,
                onHover: pointerHoverHandler,
                onClick: (_evt, elements) => {
                    if (elements && elements.length > 0) {
                        const m = merchantLabels[elements[0].index];
                        if (m) toggleSearchMerchant(m);
                    }
                },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: context => '₹' + context.parsed.x.toLocaleString('en-IN')
                        }
                    }
                },
                scales: {
                    x: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } },
                    y: { grid: { display: false }, ticks: { color: '#9CA3AF' } }
                }
            }
        });

        // Inflow Channels Horizontal Bar Chart (Bank Mode)
        const inflowRow = document.getElementById('inflowChartsRow');
        if (activeTab === 'bank') {
            inflowRow.style.display = 'block';

            const inflowTotals = {};
            filtered.filter(tx => tx.amount > 0).forEach(tx => {
                const channel = tx.merchant || 'Unknown';
                inflowTotals[channel] = (inflowTotals[channel] || 0.0) + tx.amount;
            });

            const sortedInflows = Object.entries(inflowTotals).sort((a, b) => b[1] - a[1]).slice(0, 10);
            const inflowLabels = sortedInflows.map(m => m[0]);
            const inflowValues = sortedInflows.map(m => m[1]);

            if (inflowChart) inflowChart.destroy();
            const inflowCtx = document.getElementById('inflowChart').getContext('2d');
            inflowChart = new Chart(inflowCtx, {
                type: 'bar',
                data: {
                    labels: inflowLabels,
                    datasets: [{
                        label: 'Total Inflow',
                        data: inflowValues,
                        backgroundColor: 'rgba(16, 185, 129, 0.75)',
                        borderRadius: 6,
                        hoverBackgroundColor: '#10B981'
                    }]
                },
                options: {
                    indexAxis: 'y',
                    responsive: true,
                    maintainAspectRatio: false,
                    onHover: pointerHoverHandler,
                    onClick: (_evt, elements) => {
                        if (elements && elements.length > 0) {
                            const ch = inflowLabels[elements[0].index];
                            if (ch) toggleSearchMerchant(ch);
                        }
                    },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            callbacks: {
                                label: context => '₹' + context.parsed.x.toLocaleString('en-IN')
                            }
                        }
                    },
                    scales: {
                        x: { grid: { color: 'rgba(255,255,255,0.04)' }, ticks: { color: '#9CA3AF' } },
                        y: { grid: { display: false }, ticks: { color: '#9CA3AF' } }
                    }
                }
            });
        } else {
            inflowRow.style.display = 'none';
            if (inflowChart) {
                inflowChart.destroy();
                inflowChart = null;
            }
        }
    }

    function setInsightMode(mode) {
        if (activeInsightMode === mode) return;
        activeInsightMode = mode;
        document.getElementById('btnToggleGemini').classList.toggle('active', mode === 'gemini');
        document.getElementById('btnToggleRules').classList.toggle('active', mode === 'rules');
        updateDashboard();
    }

    function renderInsights(filtered, monthsList, totalDebited) {
        const container = document.getElementById('insightsContainer');
        const ALLOWED_INSIGHT_TYPES = ['info', 'warning', 'success', 'danger'];
        const activeInsights = getActiveTabInsights();

        if (activeInsights.length > 0 && activeInsightMode === 'gemini') {
            let geminiHTML = '';
            activeInsights.forEach(ins => {
                const rawType = String(ins.type || 'info').toLowerCase();
                const typeCls = ALLOWED_INSIGHT_TYPES.includes(rawType) ? rawType : 'info';
                let icon = '💡';
                if (typeCls === 'warning') icon = '⚠️';
                else if (typeCls === 'danger') icon = '🛑';
                else if (typeCls === 'success') icon = '✨';
                const safeMsg = FinSightCore.sanitizeInsightHtml(ins.message);

                geminiHTML += `
                    <div class="insight-card ${typeCls}">
                        <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 0.4rem;">
                            <span style="font-size: 1.15rem; line-height: 1;">${icon}</span>
                            <strong style="text-transform: uppercase; font-size: 0.75rem; letter-spacing: 0.5px; color: var(--text-primary);">${typeCls} Gemini Coach Alert</strong>
                        </div>
                        <div style="line-height: 1.5; color: #E5E7EB;">${safeMsg}</div>
                    </div>`;
            });
            container.innerHTML = geminiHTML;
            return;
        }

        const selectedCard = document.getElementById('cardFilter').value;
        let insightsHTML = '';

        if (activeTab === 'bank') {
            const bankKpis = FinSightCore.computeBankKPIs(filtered);
            const { totalInflow, totalOutflow, netSavings, savingsRate } = bankKpis;

            const monthlyInflows = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && tx.amount > 0).reduce((sum, tx) => sum + tx.amount, 0.0)
            );
            const monthlyOutflows = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && tx.amount < 0).reduce((sum, tx) => sum + Math.abs(tx.amount), 0.0)
            );

            const activeMonths = monthsList.filter((_m, idx) => monthlyInflows[idx] > 0 || monthlyOutflows[idx] > 0);
            if (activeMonths.length >= 2) {
                const lm = activeMonths[activeMonths.length - 1];
                const pm = activeMonths[activeMonths.length - 2];
                const lmIdx = monthsList.indexOf(lm);
                const pmIdx = monthsList.indexOf(pm);

                const lmNet = monthlyInflows[lmIdx] - monthlyOutflows[lmIdx];
                const pmNet = monthlyInflows[pmIdx] - monthlyOutflows[pmIdx];
                const verb = lmNet >= 0 ? 'savings' : 'deficit';
                const pmVerb = pmNet >= 0 ? 'savings' : 'deficit';
                const typeClass = lmNet >= pmNet ? 'success' : 'warning';

                insightsHTML += `
                    <div class="insight-card ${typeClass}">
                        Latest Month (${FinSightCore.escapeHtml(lm)}) net cash flow was a <strong>${verb} of ₹${Math.abs(lmNet).toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong> (compared to a ${pmVerb} of ₹${Math.abs(pmNet).toLocaleString('en-IN', { maximumFractionDigits: 0 })} in ${FinSightCore.escapeHtml(pm)}).
                    </div>`;
            }

            if (netSavings >= 0) {
                insightsHTML += `
                    <div class="insight-card success">
                        Overall net savings of <strong>₹${netSavings.toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong> captured. Your cumulative savings rate is <strong>${savingsRate.toFixed(1)}%</strong>.
                    </div>`;
            } else {
                insightsHTML += `
                    <div class="insight-card warning">
                        Overall net deficit of <strong>₹${Math.abs(netSavings).toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong>. Outflows exceeded inflows by <strong>${Math.abs(savingsRate).toFixed(1)}%</strong>.
                    </div>`;
            }

            const categoryTotals = {};
            filtered.filter(tx => tx.amount < 0).forEach(tx => {
                categoryTotals[tx.category] = (categoryTotals[tx.category] || 0.0) + Math.abs(tx.amount);
            });
            const sortedCategories = Object.entries(categoryTotals).sort((a, b) => b[1] - a[1]);
            if (sortedCategories.length > 0) {
                const [topCat, topAmt] = sortedCategories[0];
                const catPct = totalOutflow > 0 ? (topAmt / totalOutflow * 100.0) : 0.0;
                insightsHTML += `
                    <div class="insight-card info">
                        <strong>${FinSightCore.escapeHtml(topCat)}</strong> is your primary outflow channel, accounting for <strong>₹${topAmt.toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong> (${catPct.toFixed(1)}% of all debits).
                    </div>`;
            }

            const highValueOutflows = filtered.filter(tx => tx.amount < 0 && Math.abs(tx.amount) > 20000.0);
            if (highValueOutflows.length > 0) {
                insightsHTML += `
                    <div class="insight-card warning">
                        Identified <strong>${highValueOutflows.length}</strong> high-value outflows (> ₹20,000). Review these in the transaction ledger.
                    </div>`;
            }
        } else {
            const monthlySpending = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && !tx.is_payment && tx.amount < 0).reduce((sum, tx) => sum + Math.abs(tx.amount), 0.0)
            );
            const monthlyCredits = monthsList.map(m =>
                filtered.filter(tx => tx.month === m && !tx.is_payment && tx.amount > 0).reduce((sum, tx) => sum + tx.amount, 0.0)
            );

            const activeSpendMonths = monthsList.filter((_m, idx) => monthlySpending[idx] > 0);
            if (activeSpendMonths.length >= 2) {
                const lm = activeSpendMonths[activeSpendMonths.length - 1];
                const pm = activeSpendMonths[activeSpendMonths.length - 2];
                const lmIdx = monthsList.indexOf(lm);
                const pmIdx = monthsList.indexOf(pm);
                const lmNet = monthlySpending[lmIdx] - monthlyCredits[lmIdx];
                const pmNet = monthlySpending[pmIdx] - monthlyCredits[pmIdx];

                if (pmNet > 0) {
                    const diffPct = ((lmNet - pmNet) / pmNet) * 100.0;
                    const arrow = diffPct > 0 ? 'increased' : 'decreased';
                    const cardScope = selectedCard !== 'ALL' ? `for card <strong>${FinSightCore.escapeHtml(selectedCard)}</strong> ` : '';
                    const typeClass = diffPct > 15.0 ? 'warning' : 'success';
                    insightsHTML += `
                        <div class="insight-card ${typeClass}">
                            Your net spending ${cardScope}in the latest month (${FinSightCore.escapeHtml(lm)}) ${arrow} by <strong>${Math.abs(diffPct).toFixed(1)}%</strong> compared to the previous month (${FinSightCore.escapeHtml(pm)}).
                        </div>`;
                }
            }

            const monthlyNets = monthsList.map((_m, idx) => monthlySpending[idx] - monthlyCredits[idx]).filter(v => v > 0);
            if (monthlyNets.length >= 2) {
                const sum = monthlyNets.reduce((a, b) => a + b, 0);
                const mean = sum / monthlyNets.length;
                const squaredDiffs = monthlyNets.map(v => Math.pow(v - mean, 2));
                const stdDev = Math.sqrt(squaredDiffs.reduce((a, b) => a + b, 0) / (monthlyNets.length - 1));
                if (mean > 0) {
                    const cv = (stdDev / mean) * 100.0;
                    const level = cv > 50.0 ? 'High' : cv > 25.0 ? 'Moderate' : 'Low';
                    const typeClass = level === 'High' ? 'warning' : 'success';
                    insightsHTML += `
                        <div class="insight-card ${typeClass}">
                            Spending has <strong>${level}</strong> volatility (${cv.toFixed(1)}% CV). ${level === 'High' ? 'Your expenses fluctuate significantly month-to-month.' : 'Your monthly spending remains relatively stable.'}
                        </div>`;
                }
            }

            const categoryTotals = {};
            filtered.filter(tx => !tx.is_payment && tx.amount < 0).forEach(tx => {
                categoryTotals[tx.category] = (categoryTotals[tx.category] || 0.0) + Math.abs(tx.amount);
            });
            const sortedCategories = Object.entries(categoryTotals).sort((a, b) => b[1] - a[1]);
            if (sortedCategories.length > 0) {
                const [topCat, topCatAmt] = sortedCategories[0];
                const catPct = totalDebited > 0 ? (topCatAmt / totalDebited * 100.0) : 0.0;
                insightsHTML += `
                    <div class="insight-card info">
                        <strong>${FinSightCore.escapeHtml(topCat)}</strong> is the primary spending driver, accounting for <strong>₹${topCatAmt.toLocaleString('en-IN', { maximumFractionDigits: 0 })}</strong> (${catPct.toFixed(1)}% of all debits).
                    </div>`;
            }

            const daysOrder = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
            const dayTotals = {};
            filtered.filter(tx => !tx.is_payment && tx.amount < 0).forEach(tx => {
                const dateParts = tx.date.split(' ')[0].split('-');
                const dateObj = new Date(dateParts[0], dateParts[1] - 1, dateParts[2]);
                const dayName = dateObj.toLocaleDateString('en-US', { weekday: 'long' });
                dayTotals[dayName] = (dayTotals[dayName] || 0.0) + Math.abs(tx.amount);
            });
            const totalSpent = daysOrder.reduce((sum, d) => sum + (dayTotals[d] || 0.0), 0.0);
            const weekendSpent = (dayTotals.Saturday || 0.0) + (dayTotals.Sunday || 0.0);
            const weekendRatio = totalSpent > 0 ? (weekendSpent / totalSpent * 100.0) : 0.0;
            if (weekendRatio > 35.0) {
                insightsHTML += `
                    <div class="insight-card info">
                        Weekend spending is highly active at <strong>${weekendRatio.toFixed(1)}%</strong> of total spend. Keep track of leisure outlays.
                    </div>`;
            }

            const highValueTxs = filtered.filter(tx => !tx.is_payment && Math.abs(tx.amount) > 20000.0);
            if (highValueTxs.length > 0) {
                insightsHTML += `
                    <div class="insight-card warning">
                        Identified <strong>${highValueTxs.length}</strong> high-value transactions (> ₹20,000). Inspect them in the transaction ledger below.
                    </div>`;
            }
        }

        container.innerHTML = insightsHTML || `
            <div class="insight-card success">
                No significant anomalies or warning patterns detected. All transactions are within stable ranges.
            </div>`;
    }

    window.switchTab = switchTab;
    window.setInsightMode = setInsightMode;
    window.sortTable = sortTable;
})();
