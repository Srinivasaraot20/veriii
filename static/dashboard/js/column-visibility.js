/**
 * Global Column Visibility (COLUMNS) Engine
 * Automatically attaches a Material UI pill-toggle COLUMNS dropdown to all
 * dashboard data tables (unless opted out with data-no-col-toggle="true" or < 3 columns).
 */
(function () {
    'use strict';

    function slugify(text) {
        return (text || '')
            .toLowerCase()
            .replace(/[^a-z0-9]+/g, '_')
            .replace(/^_+|_+$/g, '') || 'col';
    }

    function isCheckboxHeader(th) {
        if (!th) return false;
        if (th.classList.contains('sel-col')) return true;
        return !!th.querySelector('input[type="checkbox"]');
    }

    function setupTable(table, tableIndex) {
        if (!table || table.dataset.colToggleInit === 'true') return;
        if (table.getAttribute('data-no-col-toggle') === 'true') return;
        if (table.closest('.modal')) return;

        var thead = table.querySelector('thead');
        if (!thead) return;
        var headerRow = thead.querySelector('tr');
        if (!headerRow) return;
        var ths = Array.prototype.slice.call(headerRow.children).filter(function (el) {
            return el.tagName === 'TH';
        });
        if (ths.length < 3) return;

        table.dataset.colToggleInit = 'true';

        // Ensure horizontal scrolling on table wrapper
        var wrapper = table.closest('.table-responsive');
        if (wrapper) {
            wrapper.style.overflowX = 'auto';
        }

        // Build column metadata from <th>s
        var columns = [];
        var firstDataColKey = null;
        var usedKeys = {};

        ths.forEach(function (th, idx) {
            if (isCheckboxHeader(th)) return;

            var label = (th.getAttribute('data-col-label') || th.textContent || '').trim();
            if (!label) label = 'Column ' + (idx + 1);

            var key = th.getAttribute('data-col');
            if (!key) {
                key = slugify(label);
                if (usedKeys[key]) {
                    key = key + '_' + idx;
                }
                th.setAttribute('data-col', key);
            }
            usedKeys[key] = true;

            if (!firstDataColKey) firstDataColKey = key;

            var defaultVisibleAttr = th.getAttribute('data-default-visible');
            var defaultVisible = defaultVisibleAttr === 'false' ? false : true;

            columns.push({
                key: key,
                label: label,
                index: idx,
                defaultVisible: defaultVisible
            });

            // Sync data-col onto every <td> in this column index
            var rows = table.querySelectorAll('tbody tr');
            rows.forEach(function (row) {
                var cell = row.children[idx];
                if (cell && !cell.hasAttribute('colspan') && !cell.getAttribute('data-col')) {
                    cell.setAttribute('data-col', key);
                }
            });
        });

        if (!columns.length) return;

        // Locate or inject the COLUMNS dropdown UI
        var existingWrapper = document.getElementById('columnsDropdownWrapper');
        var dropdownWrapper = null;
        if (existingWrapper && !existingWrapper.dataset.boundTable) {
            dropdownWrapper = existingWrapper;
            dropdownWrapper.dataset.boundTable = 'true';
        } else {
            dropdownWrapper = document.createElement('div');
            dropdownWrapper.className = 'columns-dropdown-wrapper col-visibility-trigger';
            dropdownWrapper.innerHTML =
                '<button type="button" class="btn btn-outline-secondary btn-sm d-flex align-items-center gap-1" aria-expanded="false">' +
                    '<i class="bi bi-layout-three-columns"></i>' +
                    '<span class="fw-semibold">COLUMNS</span>' +
                '</button>' +
                '<div class="columns-dropdown-menu p-2" role="menu">' +
                    '<div class="mb-2">' +
                        '<input type="text" class="form-control form-control-sm col-search-input" placeholder="Find column..." autocomplete="off">' +
                    '</div>' +
                    '<div class="columns-toggle-list"></div>' +
                    '<div class="d-flex justify-content-between align-items-center border-top pt-2 mt-2 px-1 small">' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-secondary col-hide-all">HIDE ALL</button>' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-muted col-reset">Reset</button>' +
                        '<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none fw-semibold text-primary col-show-all">SHOW ALL</button>' +
                    '</div>' +
                '</div>';

            var toolbar = document.createElement('div');
            toolbar.className = 'd-flex justify-content-end align-items-center mb-2';
            toolbar.appendChild(dropdownWrapper);

            var anchor = wrapper || table;
            if (anchor.parentNode) {
                anchor.parentNode.insertBefore(toolbar, anchor);
            }
        }

        var toggleBtn = dropdownWrapper.querySelector('button');
        var dropdownMenu = dropdownWrapper.querySelector('.columns-dropdown-menu');
        var searchInput = dropdownWrapper.querySelector('.col-search-input') || dropdownWrapper.querySelector('#columnSearchInput');
        var toggleList = dropdownWrapper.querySelector('.columns-toggle-list');
        var hideAllBtn = dropdownWrapper.querySelector('.col-hide-all') || dropdownWrapper.querySelector('#hideAllColsBtn');
        var showAllBtn = dropdownWrapper.querySelector('.col-show-all') || dropdownWrapper.querySelector('#showAllColsBtn');
        var resetBtn = dropdownWrapper.querySelector('.col-reset') || dropdownWrapper.querySelector('#resetColsBtn');

        var pathname = window.location.pathname || '/';
        var STORAGE_KEY = (pathname.indexOf('/dashboard/applications') === 0)
            ? 'csc_cols_applications_table'
            : ('csc_cols_' + pathname + '_' + tableIndex);

        function getDefaultState() {
            var state = {};
            columns.forEach(function (c) {
                state[c.key] = c.defaultVisible;
            });
            return state;
        }

        function getAllVisibleState() {
            var state = {};
            columns.forEach(function (c) {
                state[c.key] = true;
            });
            return state;
        }

        function loadState() {
            try {
                var raw = localStorage.getItem(STORAGE_KEY);
                if (!raw) return getDefaultState();
                var parsed = JSON.parse(raw);
                var state = getDefaultState();
                columns.forEach(function (c) {
                    if (typeof parsed[c.key] === 'boolean') {
                        state[c.key] = parsed[c.key];
                    }
                });
                return state;
            } catch (e) {
                return getDefaultState();
            }
        }

        function saveState(state) {
            try {
                localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
            } catch (e) {}
        }

        function applyColumnVisibility(state) {
            columns.forEach(function (c) {
                var visible = state[c.key] !== false;
                var cells = table.querySelectorAll('[data-col="' + c.key + '"]');
                cells.forEach(function (el) {
                    el.style.display = visible ? '' : 'none';
                });
                var input = toggleList.querySelector('input[data-col-key="' + c.key + '"]');
                if (input) input.checked = visible;
            });
        }

        var currentState = loadState();
        toggleList.innerHTML = '';

        columns.forEach(function (c) {
            var label = document.createElement('label');
            label.className = 'columns-toggle-item mb-0';
            label.setAttribute('data-col-label', c.label.toLowerCase());
            label.innerHTML =
                '<span class="mui-switch">' +
                    '<input type="checkbox" role="switch" data-col-key="' + c.key + '"' +
                    (currentState[c.key] !== false ? ' checked' : '') + '>' +
                    '<span class="mui-switch-track"><span class="mui-switch-thumb"></span></span>' +
                '</span>' +
                '<span>' + c.label + '</span>';

            var checkbox = label.querySelector('input');
            checkbox.addEventListener('change', function () {
                currentState[c.key] = checkbox.checked;
                saveState(currentState);
                applyColumnVisibility(currentState);
            });
            toggleList.appendChild(label);
        });

        applyColumnVisibility(currentState);

        toggleBtn.addEventListener('click', function (e) {
            e.stopPropagation();
            var isOpen = dropdownMenu.classList.toggle('show');
            toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            if (isOpen && searchInput) {
                searchInput.focus();
            }
        });

        document.addEventListener('click', function (e) {
            if (!dropdownWrapper.contains(e.target)) {
                dropdownMenu.classList.remove('show');
                toggleBtn.setAttribute('aria-expanded', 'false');
            }
        });

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                var term = searchInput.value.trim().toLowerCase();
                var items = toggleList.querySelectorAll('.columns-toggle-item');
                items.forEach(function (item) {
                    var text = item.getAttribute('data-col-label') || '';
                    item.style.display = (!term || text.indexOf(term) !== -1) ? 'flex' : 'none';
                });
            });
        }

        if (hideAllBtn) {
            hideAllBtn.addEventListener('click', function () {
                columns.forEach(function (c) {
                    currentState[c.key] = (c.key === firstDataColKey);
                });
                saveState(currentState);
                applyColumnVisibility(currentState);
            });
        }

        if (showAllBtn) {
            showAllBtn.addEventListener('click', function () {
                currentState = getAllVisibleState();
                saveState(currentState);
                applyColumnVisibility(currentState);
            });
        }

        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                currentState = getDefaultState();
                saveState(currentState);
                applyColumnVisibility(currentState);
            });
        }
    }

    function initColumnVisibility() {
        var tables = document.querySelectorAll('table');
        var idx = 0;
        tables.forEach(function (table) {
            setupTable(table, idx++);
        });
    }

    window.initColumnVisibility = initColumnVisibility;

    document.addEventListener('DOMContentLoaded', function () {
        initColumnVisibility();

        if (typeof MutationObserver !== 'undefined') {
            var observer = new MutationObserver(function (mutations) {
                var hasNewTable = mutations.some(function (m) {
                    return m.addedNodes && m.addedNodes.length > 0;
                });
                if (hasNewTable) {
                    initColumnVisibility();
                }
            });
            observer.observe(document.body, { childList: true, subtree: true });
        }
    });
})();
