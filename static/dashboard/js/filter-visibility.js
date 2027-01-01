/**
 * Global Filter Visibility (FILTERS) Engine
 * Completely independent from Column Visibility (COLUMNS).
 * Automatically detects filter forms (form[method="get"]) on dashboard listing pages,
 * injects a FILTERS button beside COLUMNS, and persists per-user/per-page settings
 * in Django's FilterVisibilityConfig model via /dashboard/api/filter-visibility/.
 */
(function () {
    'use strict';

    function getCookie(name) {
        var cookieValue = null;
        if (document.cookie && document.cookie !== '') {
            var cookies = document.cookie.split(';');
            for (var i = 0; i < cookies.length; i++) {
                var cookie = cookies[i].trim();
                if (cookie.substring(0, name.length + 1) === (name + '=')) {
                    cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
                    break;
                }
            }
        }
        return cookieValue;
    }

    function getPageKey() {
        var pathname = window.location.pathname || '/';
        var params = new URLSearchParams(window.location.search || '');
        var status = params.get('status');
        if (pathname === '/dashboard/applications/' && (status === 'submitted' || status === 'draft')) {
            return pathname + '?status=' + status;
        }
        return pathname;
    }

    function findFilterForm() {
        var forms = document.querySelectorAll('form[method="get"], form[method="GET"]');
        for (var i = 0; i < forms.length; i++) {
            var f = forms[i];
            if (f.closest('.modal') || f.closest('nav')) continue;
            var controls = f.querySelectorAll('input:not([type="hidden"]):not([type="submit"]):not([type="button"]), select');
            if (controls.length >= 2) {
                return f;
            }
        }
        return null;
    }

    function extractFilters(form) {
        var filters = [];
        var seen = {};
        var controls = form.querySelectorAll('input:not([type="hidden"]):not([type="submit"]):not([type="button"]), select');

        controls.forEach(function (ctrl) {
            var name = ctrl.getAttribute('name');
            if (!name || seen[name]) return;
            seen[name] = true;

            var container = ctrl.closest('[class*="col-"]') || ctrl.parentElement;
            if (!container) return;

            var labelText = '';
            var labelEl = ctrl.id ? form.querySelector('label[for="' + ctrl.id + '"]') : null;
            if (!labelEl) {
                labelEl = container.querySelector('label');
            }
            if (labelEl) {
                labelText = labelEl.textContent.trim();
            } else {
                labelText = ctrl.getAttribute('placeholder') || name.replace(/_/g, ' ');
            }

            filters.push({
                key: name,
                label: labelText,
                container: container,
                control: ctrl
            });
        });
        return filters;
    }

    function clearControlValue(ctrl) {
        if (!ctrl) return;
        if (ctrl.tagName === 'SELECT') {
            ctrl.value = '';
            if (ctrl.tomselect) {
                ctrl.tomselect.clear(true);
            }
        } else if (ctrl.type === 'checkbox' || ctrl.type === 'radio') {
            ctrl.checked = false;
        } else {
            ctrl.value = '';
        }
    }

    function initFilterVisibility() {
        var form = findFilterForm();
        if (!form || form.dataset.filterVisInit === 'true') return;
        form.dataset.filterVisInit = 'true';

        var filters = extractFilters(form);
        if (!filters.length) return;

        var pageKey = getPageKey();
        var LOCAL_KEY = 'csc_filters_' + pageKey;

        // Build FILTERS button & dropdown
        var wrapper = document.createElement('div');
        wrapper.className = 'filters-dropdown-wrapper';
        wrapper.id = 'filtersDropdownWrapper';
        wrapper.innerHTML =
            '<button type="button" class="btn btn-outline-secondary btn-sm d-flex align-items-center gap-1" id="filtersToggleBtn" aria-expanded="false">' +
                '<i class="bi bi-funnel"></i>' +
                '<span class="fw-semibold">FILTERS</span>' +
            '</button>' +
            '<div class="filters-dropdown-menu p-2" id="filtersDropdownMenu" role="menu">' +
                '<div class="mb-2">' +
                    '<input type="text" class="form-control form-control-sm" id="filterSearchInput" placeholder="Find filter..." autocomplete="off">' +
                '</div>' +
                '<div class="filters-toggle-list" id="filtersToggleList"></div>' +
                '<div class="border-top pt-2 mt-2 px-1">' +
                    '<div class="input-group input-group-sm mb-2">' +
                        '<input type="text" class="form-control" id="addCustomFilterInput" placeholder="Add filter key (e.g. batch_code)" autocomplete="off">' +
                        '<button type="button" class="btn btn-outline-primary" id="addCustomFilterBtn" title="Add Filter">+</button>' +
                    '</div>' +
                    '<div class="d-flex justify-content-between align-items-center small">' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-secondary" id="hideAllFiltersBtn">HIDE ALL</button>' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-muted" id="resetFiltersBtn">Reset</button>' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-primary" id="showAllFiltersBtn">SHOW ALL</button>' +
                    '</div>' +
                '</div>' +
            '</div>';

        // Place FILTERS button right beside COLUMNS button if present, else above the table/form
        var colsWrapper = document.getElementById('columnsDropdownWrapper') || document.querySelector('.col-visibility-trigger');
        if (colsWrapper && colsWrapper.parentNode) {
            colsWrapper.parentNode.style.gap = '0.5rem';
            colsWrapper.parentNode.insertBefore(wrapper, colsWrapper);
        } else {
            var toolbar = document.createElement('div');
            toolbar.className = 'd-flex justify-content-end align-items-center gap-2 mb-2';
            toolbar.appendChild(wrapper);
            form.parentNode.insertBefore(toolbar, form);
        }

        var toggleBtn = wrapper.querySelector('#filtersToggleBtn');
        var dropdownMenu = wrapper.querySelector('#filtersDropdownMenu');
        var searchInput = wrapper.querySelector('#filterSearchInput');
        var toggleList = wrapper.querySelector('#filtersToggleList');
        var hideAllBtn = wrapper.querySelector('#hideAllFiltersBtn');
        var showAllBtn = wrapper.querySelector('#showAllFiltersBtn');
        var resetBtn = wrapper.querySelector('#resetFiltersBtn');
        var addCustomInput = wrapper.querySelector('#addCustomFilterInput');
        var addCustomBtn = wrapper.querySelector('#addCustomFilterBtn');

        function getDefaultState() {
            var state = {};
            filters.forEach(function (f) { state[f.key] = true; });
            return state;
        }

        var currentState = getDefaultState();
        var customFilters = [];

        function saveToBackend() {
            try {
                localStorage.setItem(LOCAL_KEY, JSON.stringify({
                    visible_filters: currentState,
                    custom_filters: customFilters
                }));
            } catch (e) {}

            fetch('/dashboard/api/filter-visibility/save/', {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCookie('csrftoken') || ''
                },
                body: JSON.stringify({
                    page_key: pageKey,
                    visible_filters: currentState,
                    custom_filters: customFilters
                })
            }).catch(function () {});
        }

        function applyFilterVisibility() {
            filters.forEach(function (f) {
                var visible = currentState[f.key] !== false;
                f.container.style.display = visible ? '' : 'none';
                if (!visible) {
                    clearControlValue(f.control);
                }
                var input = toggleList.querySelector('input[data-filter-key="' + f.key + '"]');
                if (input) input.checked = visible;
            });
        }

        function renderList() {
            toggleList.innerHTML = '';
            filters.forEach(function (f) {
                var item = document.createElement('label');
                item.className = 'filters-toggle-item mb-0';
                item.setAttribute('data-filter-label', f.label.toLowerCase());
                item.innerHTML =
                    '<span class="filters-toggle-left">' +
                        '<span class="fv-switch">' +
                            '<input type="checkbox" role="switch" data-filter-key="' + f.key + '"' +
                            (currentState[f.key] !== false ? ' checked' : '') + '>' +
                            '<span class="fv-switch-track"><span class="fv-switch-thumb"></span></span>' +
                        '</span>' +
                        '<span class="filters-toggle-label">' + f.label + '</span>' +
                    '</span>' +
                    (f.isCustom ? '<button type="button" class="btn btn-link btn-sm p-0 text-danger text-decoration-none ms-1" data-remove-custom="' + f.key + '" title="Remove custom filter">&times;</button>' : '');

                var checkbox = item.querySelector('input[type="checkbox"]');
                checkbox.addEventListener('change', function () {
                    currentState[f.key] = checkbox.checked;
                    applyFilterVisibility();
                    saveToBackend();
                });

                var removeBtn = item.querySelector('[data-remove-custom]');
                if (removeBtn) {
                    removeBtn.addEventListener('click', function (e) {
                        e.preventDefault();
                        e.stopPropagation();
                        customFilters = customFilters.filter(function (k) { return k !== f.key; });
                        delete currentState[f.key];
                        if (f.container && f.container.parentNode) {
                            f.container.parentNode.removeChild(f.container);
                        }
                        filters = filters.filter(function (x) { return x.key !== f.key; });
                        renderList();
                        saveToBackend();
                    });
                }

                toggleList.appendChild(item);
            });
        }

        // Load from localStorage first for instant render, then sync from Django DB
        try {
            var cached = localStorage.getItem(LOCAL_KEY);
            if (cached) {
                var parsed = JSON.parse(cached);
                if (parsed && parsed.visible_filters) {
                    Object.keys(parsed.visible_filters).forEach(function (k) {
                        currentState[k] = parsed.visible_filters[k];
                    });
                }
            }
        } catch (e) {}

        renderList();
        applyFilterVisibility();

        fetch('/dashboard/api/filter-visibility/?page_key=' + encodeURIComponent(pageKey), {
            credentials: 'same-origin'
        })
            .then(function (r) { return r.ok ? r.json() : null; })
            .then(function (data) {
                if (!data) return;
                if (data.visible_filters && Object.keys(data.visible_filters).length > 0) {
                    Object.keys(data.visible_filters).forEach(function (k) {
                        currentState[k] = data.visible_filters[k];
                    });
                    renderList();
                    applyFilterVisibility();
                }
            })
            .catch(function () {});

        toggleBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            var isOpen = dropdownMenu.classList.toggle('show');
            toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            if (isOpen && searchInput) searchInput.focus();
        });

        document.addEventListener('click', function (e) {
            if (!wrapper.contains(e.target)) {
                dropdownMenu.classList.remove('show');
                toggleBtn.setAttribute('aria-expanded', 'false');
            }
        });

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                var term = searchInput.value.trim().toLowerCase();
                var items = toggleList.querySelectorAll('.filters-toggle-item');
                items.forEach(function (item) {
                    var text = item.getAttribute('data-filter-label') || '';
                    item.style.display = (!term || text.indexOf(term) !== -1) ? 'flex' : 'none';
                });
            });
        }

        if (hideAllBtn) {
            hideAllBtn.addEventListener('click', function () {
                filters.forEach(function (f) { currentState[f.key] = false; });
                applyFilterVisibility();
                saveToBackend();
            });
        }

        if (showAllBtn) {
            showAllBtn.addEventListener('click', function () {
                filters.forEach(function (f) { currentState[f.key] = true; });
                applyFilterVisibility();
                saveToBackend();
            });
        }

        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                currentState = getDefaultState();
                applyFilterVisibility();
                saveToBackend();
            });
        }

        if (addCustomBtn && addCustomInput) {
            addCustomBtn.addEventListener('click', function () {
                var key = addCustomInput.value.trim().replace(/[^a-zA-Z0-9_]/g, '');
                if (!key) return;
                var existing = filters.find(function (f) { return f.key === key; });
                if (existing) {
                    currentState[key] = true;
                    applyFilterVisibility();
                    saveToBackend();
                    addCustomInput.value = '';
                    return;
                }
                var colDiv = document.createElement('div');
                colDiv.className = 'col-md-2';
                colDiv.innerHTML =
                    '<label class="form-label" for="custom_filter_' + key + '">' + key.replace(/_/g, ' ') + '</label>' +
                    '<input type="text" class="form-control" id="custom_filter_' + key + '" name="' + key + '" placeholder="' + key + '">';
                form.appendChild(colDiv);
                var newFilter = {
                    key: key,
                    label: key.replace(/_/g, ' '),
                    container: colDiv,
                    control: colDiv.querySelector('input'),
                    isCustom: true
                };
                filters.push(newFilter);
                customFilters.push(key);
                currentState[key] = true;
                addCustomInput.value = '';
                renderList();
                applyFilterVisibility();
                saveToBackend();
            });
        }
    }

    window.initFilterVisibility = initFilterVisibility;
    document.addEventListener('DOMContentLoaded', initFilterVisibility);
})();
