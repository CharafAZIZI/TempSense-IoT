(function () {
    'use strict';

    const main = document.getElementById('dashboardMain');
    if (!main) return;

    const API_GET = main.dataset.apiGet;
    const API_LATEST = main.dataset.apiLatest;
    const API_INCIDENT_STATUS = main.dataset.apiIncidentStatus;
    const API_INCIDENT_ACK = main.dataset.apiIncidentAck;
    const LOGIN_URL = main.dataset.loginUrl;
    const REFRESH_INTERVAL = 10000;
    const INCIDENT_REFRESH_INTERVAL = 10000;
    const ITEMS_PER_PAGE = 10;
    const csrfInput = document.querySelector(
        '#csrfTokenHolder input[name="csrfmiddlewaretoken"]'
    );
    const csrfToken = csrfInput ? csrfInput.value : '';

    const searchParams = new URLSearchParams(window.location.search);
    const dateDebut = searchParams.get('date_debut') || '';
    const dateFin = searchParams.get('date_fin') || '';

    let measurements = [];
    let latest = null;
    let lastHistoryLatestDate = null;
    let temperatureCurrentPage = 1;
    let humidityCurrentPage = 1;
    let temperatureChart = null;
    let humidityChart = null;
    let currentIncidentId = null;
    let incidentDraftDirty = {};

    function redirectToLogin() {
        window.location.href = LOGIN_URL + '?next=' +
            encodeURIComponent(window.location.pathname + window.location.search);
    }

    function createChart(canvasId, label, color, unit) {
        const context = document.getElementById(canvasId);
        if (!context) return null;
        return new Chart(context, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: label,
                    data: [],
                    borderColor: color,
                    backgroundColor: color + '18',
                    borderWidth: 2.5,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 3,
                    pointHoverRadius: 6,
                    pointBackgroundColor: color
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { intersect: false, mode: 'index' },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: '#172554',
                        padding: 12,
                        callbacks: {
                            label: function (ctx) {
                                return label + ': ' + ctx.parsed.y + ' ' + unit;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        grid: { display: false },
                        ticks: { maxTicksLimit: 8, color: '#94a3b8' }
                    },
                    y: {
                        beginAtZero: false,
                        ticks: {
                            color: '#94a3b8',
                            callback: function (value) { return value + ' ' + unit; }
                        },
                        grid: { color: '#f1f5f9' }
                    }
                }
            }
        });
    }

    temperatureChart = createChart('temperatureChart', 'Température', '#2563eb', '°C');
    humidityChart = createChart('humidityChart', 'Humidité', '#0891b2', '%');

    function toggleChart(type) {
        const panel = document.getElementById(
            type === 'temperature' ? 'temperaturePanel' : 'humidityPanel'
        );
        if (!panel) return;
        panel.classList.toggle('active');
        setTimeout(function () {
            const chart = type === 'temperature' ? temperatureChart : humidityChart;
            if (chart) chart.resize();
        }, 50);
    }
    window.toggleChart = toggleChart;

    function calculateAge(dateValue) {
        if (!dateValue) return 'Date inconnue';
        const date = new Date(dateValue);
        if (isNaN(date.getTime())) return 'Date invalide';
        const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
        if (seconds < 60) return 'Il y a ' + seconds + ' seconde(s)';
        const minutes = Math.floor(seconds / 60);
        if (minutes < 60) return 'Il y a ' + minutes + ' minute(s)';
        const hours = Math.floor(minutes / 60);
        if (hours < 24) return 'Il y a ' + hours + ' heure(s)';
        const days = Math.floor(hours / 24);
        return 'Il y a ' + days + ' jour(s)';
    }

    function updateAges() {
        const ageTemp = document.getElementById('temperatureAge');
        const ageHum = document.getElementById('humidityAge');
        if (!ageTemp || !ageHum) return;
        if (!latest || !latest.date) {
            ageTemp.textContent = 'Aucune donnée';
            ageHum.textContent = 'Aucune donnée';
            return;
        }
        const texte = calculateAge(latest.date);
        ageTemp.textContent = texte;
        ageHum.textContent = texte;
    }

    function updateConnectionStatus(success) {
        const dot = document.getElementById('statusDot');
        const status = document.getElementById('connectionStatus');
        if (!dot || !status) return;
        if (success) {
            dot.className = 'status-dot';
            status.textContent = 'Connecté';
        } else {
            dot.className = 'status-dot status-offline';
            status.textContent = 'Déconnecté';
        }
    }

    function normalizeMeasurement(item) {
        return {
            temperature: Number(item.temperature ?? item.temp),
            humidity: Number(item.humidity ?? item.hum),
            date: item.date ?? item.dt ?? item.timestamp
        };
    }

    function updateCards() {
        const tempEl = document.getElementById('temperatureValue');
        const humEl = document.getElementById('humidityValue');
        if (!tempEl || !humEl) return;
        if (!latest) {
            tempEl.textContent = '-- °C';
            humEl.textContent = '-- %';
            return;
        }
        tempEl.textContent = Number(latest.temperature).toFixed(1) + ' °C';
        humEl.textContent = Number(latest.humidity).toFixed(1) + ' %';
    }

    function renderPagination(containerId, currentPage, totalPages, onPageChange, hasData) {
        const container = document.getElementById(containerId);
        if (!container) return;
        container.innerHTML = '';
        if (!hasData || totalPages <= 1) return;

        const previousButton = document.createElement('button');
        previousButton.textContent = 'Précédent';
        previousButton.className = 'btn btn-sm btn-outline-primary';
        previousButton.disabled = currentPage === 1;
        previousButton.onclick = function () { onPageChange(currentPage - 1); };

        const pageInfo = document.createElement('span');
        pageInfo.textContent = 'Page ' + currentPage + ' / ' + totalPages;

        const nextButton = document.createElement('button');
        nextButton.textContent = 'Suivant';
        nextButton.className = 'btn btn-sm btn-outline-primary';
        nextButton.disabled = currentPage === totalPages;
        nextButton.onclick = function () { onPageChange(currentPage + 1); };

        container.appendChild(previousButton);
        container.appendChild(pageInfo);
        container.appendChild(nextButton);
    }

    function updateTable(options) {
        const tbody = document.getElementById(options.tbodyId);
        if (!tbody) return;
        const history = measurements.slice().reverse();
        const totalPages = Math.max(1, Math.ceil(history.length / ITEMS_PER_PAGE));
        options.onPageChangeLimit(totalPages);
        const currentPage = options.getPage();
        const start = (currentPage - 1) * ITEMS_PER_PAGE;
        const pageData = history.slice(start, start + ITEMS_PER_PAGE);
        tbody.innerHTML = '';
        if (pageData.length === 0) {
            tbody.innerHTML = '<tr><td colspan="2" class="text-center text-secondary">Aucune mesure disponible</td></tr>';
        }
        pageData.forEach(function (item) {
            const row = document.createElement('tr');
            const date = new Date(item.date);
            const tdDate = document.createElement('td');
            tdDate.textContent = date.toLocaleString('fr-FR');
            const tdValue = document.createElement('td');
            tdValue.className = options.valueClass;
            tdValue.textContent = Number(item[options.field]).toFixed(1) + ' ' + options.unit;
            row.appendChild(tdDate);
            row.appendChild(tdValue);
            tbody.appendChild(row);
        });
        renderPagination(
            options.paginationId,
            currentPage,
            totalPages,
            options.onPageChange,
            history.length > 0
        );
    }

    function updateTemperatureTable() {
        updateTable({
            tbodyId: 'temperatureHistoryBody',
            field: 'temperature',
            unit: '°C',
            valueClass: 'fw-semibold text-primary',
            paginationId: 'temperaturePagination',
            getPage: function () { return temperatureCurrentPage; },
            onPageChangeLimit: function (total) {
                temperatureCurrentPage = Math.min(temperatureCurrentPage, total);
            },
            onPageChange: function (page) {
                temperatureCurrentPage = page;
                updateTemperatureTable();
            }
        });
    }

    function updateHumidityTable() {
        updateTable({
            tbodyId: 'humidityHistoryBody',
            field: 'humidity',
            unit: '%',
            valueClass: 'fw-semibold humidity-value',
            paginationId: 'humidityPagination',
            getPage: function () { return humidityCurrentPage; },
            onPageChangeLimit: function (total) {
                humidityCurrentPage = Math.min(humidityCurrentPage, total);
            },
            onPageChange: function (page) {
                humidityCurrentPage = page;
                updateHumidityTable();
            }
        });
    }

    function updateChart(chart, field) {
        if (!chart) return;
        const labels = measurements.map(function (item) {
            return new Date(item.date).toLocaleTimeString('fr-FR', {
                hour: '2-digit', minute: '2-digit'
            });
        });
        const values = measurements.map(function (item) {
            return Number(item[field]);
        });
        chart.data.labels = labels;
        chart.data.datasets[0].data = values;
        chart.update('none');
    }

    async function fetchLatest() {
        try {
            const response = await fetch(API_LATEST, {
                method: 'GET',
                headers: { 'Accept': 'application/json' },
                cache: 'no-store'
            });
            if (response.status === 401 || response.status === 403) {
                redirectToLogin();
                return null;
            }
            if (response.status === 404) {
                latest = null;
                updateCards();
                updateAges();
                updateConnectionStatus(true);
                return null;
            }
            if (!response.ok) throw new Error('Erreur HTTP : ' + response.status);
            const result = await response.json();
            const raw = result.data || result;
            const candidate = normalizeMeasurement(raw);
            if (Number.isFinite(candidate.temperature) &&
                Number.isFinite(candidate.humidity) &&
                candidate.date && !isNaN(new Date(candidate.date).getTime())) {
                latest = candidate;
            } else {
                latest = null;
            }
            updateCards();
            updateAges();
            updateConnectionStatus(true);
            return latest ? latest.date : null;
        } catch (error) {
            console.error('Erreur API latest :', error);
            updateConnectionStatus(false);
        }
    }

    async function fetchHistory() {
        try {
            const query = new URLSearchParams({ limit: '200' });
            if (dateDebut) query.set('date_debut', dateDebut);
            if (dateFin) query.set('date_fin', dateFin);

            const response = await fetch(API_GET + '?' + query.toString(), {
                method: 'GET',
                headers: { 'Accept': 'application/json' },
                cache: 'no-store'
            });
            if (response.status === 401 || response.status === 403) {
                redirectToLogin();
                return;
            }
            if (!response.ok) throw new Error('Erreur HTTP : ' + response.status);
            const result = await response.json();
            let data = Array.isArray(result)
                ? result
                : (result.results || result.data || []);
            data = data.map(normalizeMeasurement).filter(function (item) {
                return Number.isFinite(item.temperature) &&
                    Number.isFinite(item.humidity) &&
                    item.date && !isNaN(new Date(item.date).getTime());
            });
            data.sort(function (a, b) { return new Date(a.date) - new Date(b.date); });
            measurements = data;
            updateChart(temperatureChart, 'temperature');
            updateChart(humidityChart, 'humidity');
            updateTemperatureTable();
            updateHumidityTable();
            updateConnectionStatus(true);
        } catch (error) {
            console.error('Erreur API historique :', error);
            updateConnectionStatus(false);
        }
    }

    function byId(id) {
        return document.getElementById(id);
    }

    function formatIncidentDate(value) {
        if (!value) return '—';
        const date = new Date(value);
        if (isNaN(date.getTime())) return '—';
        return date.toLocaleString('fr-FR');
    }

    function setOperatorError(numero, message) {
        const el = byId('op' + numero + '_error');
        if (!el) return;
        if (message) {
            el.textContent = message;
            el.classList.remove('d-none');
        } else {
            el.textContent = '';
            el.classList.add('d-none');
        }
    }

    function renderIncident(state) {
        const badge = byId('incidentBadge');
        const statusEl = byId('incidentStatus');
        const counterEl = byId('incidentCounter');
        const emptyEl = byId('incidentEmpty');
        if (!badge || !statusEl || !counterEl) return;

        const enCours = Boolean(state && state.en_cours);
        const compteur = state && Number.isFinite(Number(state.compteur))
            ? Number(state.compteur)
            : 0;
        counterEl.textContent = String(compteur);

        if (!enCours) {
            currentIncidentId = null;
            incidentDraftDirty = {};
            badge.textContent = 'OK';
            badge.classList.remove('bg-danger');
            badge.classList.add('bg-success');
            statusEl.textContent = "Pas d'incident";
            if (emptyEl) emptyEl.classList.remove('d-none');
            [1, 2, 3].forEach(function (n) {
                const box = byId('op' + n);
                if (box) box.classList.add('d-none');
                setOperatorError(n, '');
            });
            return;
        }

        const incident = state.incident || {};
        const incidentId = incident.id != null ? String(incident.id) : null;
        if (incidentId !== currentIncidentId) {
            currentIncidentId = incidentId;
            incidentDraftDirty = {};
            [1, 2, 3].forEach(function (n) { setOperatorError(n, ''); });
        }

        badge.textContent = 'ALERTE';
        badge.classList.remove('bg-success');
        badge.classList.add('bg-danger');
        statusEl.textContent = 'Incident en cours (T hors plage)';
        if (emptyEl) emptyEl.classList.add('d-none');

        (state.operateurs || []).forEach(function (op) {
            const n = op.numero;
            const box = byId('op' + n);
            if (!box) return;

            if (!op.visible) {
                box.classList.add('d-none');
                return;
            }
            box.classList.remove('d-none');

            const ackStatus = byId('op' + n + '_ack_status');
            if (ackStatus) {
                ackStatus.textContent = op.ack ? 'Validé ✓' : 'Non validé';
                ackStatus.classList.toggle('bg-success', Boolean(op.ack));
                ackStatus.classList.toggle('text-white', Boolean(op.ack));
                ackStatus.classList.toggle('bg-light', !op.ack);
                ackStatus.classList.toggle('text-secondary', !op.ack);
            }

            const savedEl = byId('op' + n + '_saved');
            if (savedEl) {
                savedEl.textContent = formatIncidentDate(op.saved_at);
            }

            const showEl = byId('op' + n + '_show');
            if (showEl) {
                showEl.textContent = op.message ? op.message : '—';
            }

            const formEl = byId('op' + n + '_form');
            const readonlyEl = byId('op' + n + '_readonly');
            const editable = Boolean(op.editable) && !op.ack;

            if (formEl) formEl.classList.toggle('d-none', !editable);
            if (readonlyEl) {
                if (editable) {
                    readonlyEl.classList.add('d-none');
                } else {
                    readonlyEl.classList.remove('d-none');
                    if (op.ack) {
                        readonlyEl.textContent = 'Acquittement enregistré';
                    } else if (state.role_courant === 'ADMIN') {
                        readonlyEl.textContent = 'Lecture seule (ADMIN)';
                    } else {
                        readonlyEl.textContent = 'Lecture seule (autre rôle)';
                    }
                }
            }

            if (editable) {
                const checkbox = byId('op' + n + '_ack');
                const textarea = byId('op' + n + '_comment');
                if (checkbox && !incidentDraftDirty[n]) {
                    checkbox.checked = Boolean(op.ack);
                }
                if (textarea && !incidentDraftDirty[n]) {
                    textarea.value = op.message || '';
                }
            }
        });
    }

    async function refreshIncidentStatus() {
        if (!API_INCIDENT_STATUS) return;
        try {
            const response = await fetch(API_INCIDENT_STATUS, {
                method: 'GET',
                headers: { 'Accept': 'application/json' },
                cache: 'no-store'
            });
            if (response.status === 401 || response.status === 403) {
                redirectToLogin();
                return;
            }
            if (!response.ok) {
                throw new Error('Erreur HTTP : ' + response.status);
            }
            const state = await response.json();
            renderIncident(state);
        } catch (error) {
            console.error('Erreur API incident status :', error);
        }
    }

    async function saveIncidentAck(numero, button) {
        const checkbox = byId('op' + numero + '_ack');
        const textarea = byId('op' + numero + '_comment');
        if (!textarea) return;

        if (!checkbox || !checkbox.checked) {
            setOperatorError(
                numero,
                "Veuillez cocher l'accusé de réception avant de valider."
            );
            return;
        }

        const payload = { message: textarea.value.trim() };
        if (currentIncidentId) {
            payload.incident_id = currentIncidentId;
        }

        const previousText = button ? button.textContent : '';
        if (button) {
            button.disabled = true;
            button.textContent = 'Enregistrement...';
        }
        setOperatorError(numero, '');

        try {
            const response = await fetch(API_INCIDENT_ACK, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Accept': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify(payload)
            });
            const result = await response.json().catch(function () {
                return {};
            });

            if (response.status === 401) {
                redirectToLogin();
                return;
            }
            if (response.status === 403 &&
                !/r[ôo]le|profil/i.test(result.detail || '')) {
                redirectToLogin();
                return;
            }
            if (!response.ok) {
                setOperatorError(
                    numero,
                    result.detail || ('Erreur HTTP : ' + response.status)
                );
                if (response.status === 404 || response.status === 409) {
                    await refreshIncidentStatus();
                }
                return;
            }

            incidentDraftDirty[numero] = false;
            renderIncident(result);
        } catch (error) {
            console.error('Erreur API incident ACK :', error);
            setOperatorError(
                numero,
                'Enregistrement impossible. Réessayez.'
            );
        } finally {
            if (button) {
                button.disabled = false;
                button.textContent = previousText;
            }
        }
    }

    function bindIncidentControls() {
        [1, 2, 3].forEach(function (n) {
            const textarea = byId('op' + n + '_comment');
            const checkbox = byId('op' + n + '_ack');
            const button = byId('op' + n + '_save');

            if (textarea) {
                textarea.addEventListener('input', function () {
                    incidentDraftDirty[n] = true;
                });
            }
            if (checkbox) {
                checkbox.addEventListener('change', function () {
                    incidentDraftDirty[n] = true;
                });
            }
            if (button) {
                button.addEventListener('click', function () {
                    saveIncidentAck(n, button);
                });
            }
        });
    }

    async function fetchAll() {
        await Promise.all([
            fetchLatest(),
            fetchHistory(),
            refreshIncidentStatus()
        ]);
        lastHistoryLatestDate = latest ? latest.date : null;
        const lastUpdate = document.getElementById('lastUpdate');
        if (lastUpdate) {
            lastUpdate.textContent = new Date().toLocaleTimeString('fr-FR');
        }
    }
    window.fetchAll = fetchAll;
    window.fetchMeasurements = fetchAll;

    // Toutes les 10 s, seule la derniere mesure est rechargee.
    // L'historique n'est recharge que si une nouvelle mesure est apparue.
    async function refreshLatest() {
        const date = await fetchLatest();
        if (date && date !== lastHistoryLatestDate) {
            await fetchHistory();
            lastHistoryLatestDate = date;
        }
    }

    bindIncidentControls();
    fetchAll();
    setInterval(refreshLatest, REFRESH_INTERVAL);
    setInterval(refreshIncidentStatus, INCIDENT_REFRESH_INTERVAL);
    setInterval(updateAges, 1000);
})();
