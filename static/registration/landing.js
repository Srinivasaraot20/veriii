// landing.js - Landing Page Logic for Find Registration / Continue Registration

(function() {
    'use strict';

    // DOM Elements
    const form = document.getElementById('landingSearchForm');
    const searchBySelect = document.getElementById('findSearchBy');
    const searchInput = document.getElementById('findSearchInput');
    const searchLabel = document.getElementById('findSearchLabel');
    const searchIcon = document.getElementById('findInputIcon');
    const continueBtn = document.getElementById('btnContinueFind');
    const continueBtnText = document.getElementById('btnContinueFindText');
    const continueSpinner = continueBtn.querySelector('.spinner-border');
    const resultContainer = document.getElementById('landingResultContainer');
    const searchError = document.getElementById('findSearchError');

    // API URL from form data attribute
    const findRegistrationUrl = form.dataset.findUrl;
    const registrationUrl = form.dataset.registrationUrl;

    // Configuration for search types
    const searchConfigs = {
        aadhaar: {
            label: 'Enter your Aadhaar Number',
            placeholder: 'Enter 12-digit Aadhaar Number',
            type: 'text',
            maxlength: 12,
            inputmode: 'numeric',
            autocomplete: 'off',
            icon: 'fingerprint',
            patternAttr: '[0-9]{12}',
            pattern: /^\d{12}$/,
            requiredMessage: 'Please enter your 12-digit Aadhaar Number.',
            validationMessage: 'Please enter a valid 12-digit Aadhaar Number.'
        },
        mobile: {
            label: 'Enter your Mobile Number',
            placeholder: 'Enter 10-digit Mobile Number',
            type: 'tel',
            maxlength: 10,
            inputmode: 'numeric',
            autocomplete: 'tel-national',
            icon: 'phone_android',
            patternAttr: '[6-9][0-9]{9}',
            pattern: /^[6-9]\d{9}$/,
            requiredMessage: 'Please enter your 10-digit Mobile Number.',
            validationMessage: 'Please enter a valid 10-digit Indian Mobile Number.'
        },
        email: {
            label: 'Enter your Email Address',
            placeholder: 'Enter your Email Address',
            type: 'email',
            maxlength: 254,
            inputmode: 'email',
            autocomplete: 'email',
            icon: 'email',
            patternAttr: null,
            pattern: /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/,
            requiredMessage: 'Please enter your Email Address.',
            validationMessage: 'Please enter a valid Email Address.'
        }
    };

    function normalizeIndianMobile(raw) {
        const trimmed = String(raw || '').trim();
        if (!trimmed) return null;
        if (!/^\+?[\d\s\-()]+$/.test(trimmed)) return null;
        const hasPlus = trimmed.startsWith('+');
        if (trimmed.indexOf('+', 1) !== -1) return null;

        let digits = trimmed.replace(/[\s\-()]/g, '');
        if (hasPlus) {
            if (!digits.startsWith('+91') || digits.length !== 13) return null;
            digits = digits.slice(3);
        } else if (digits.length === 14 && digits.startsWith('0091')) {
            digits = digits.slice(4);
        } else if (digits.length === 12 && digits.startsWith('91')) {
            digits = digits.slice(2);
        } else if (digits.length === 11 && digits.startsWith('0')) {
            digits = digits.slice(1);
        }

        return /^[6-9]\d{9}$/.test(digits) ? digits : null;
    }

    function escapeHtml(value) {
        return String(value ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    // Initialize
    function init() {
        setupEventListeners();
        // Match the actual dropdown value (e.g. if restored by the browser on reload/back)
        updateInputConfig(getActiveSearchType());
    }

    function getActiveSearchType() {
        const selected = searchBySelect.value;
        return Object.prototype.hasOwnProperty.call(searchConfigs, selected) ? selected : 'aadhaar';
    }

    function setupEventListeners() {
        // Search by change
        searchBySelect.addEventListener('change', function() {
            updateInputConfig(this.value);
            hideResult();
        });

        // Re-sync if restored from browser back/forward cache
        window.addEventListener('pageshow', function() {
            const current = getActiveSearchType();
            if (searchInput.getAttribute('data-type') !== current) {
                updateInputConfig(current);
                hideResult();
            }
        });

        // Input sanitization and live validation
        searchInput.addEventListener('input', function() {
            sanitizeNumericInput(this);
            hideResult();
            if (!this.value.trim()) {
                clearValidation();
                continueBtn.disabled = true;
                return;
            }
            const isValid = validateInput();
            continueBtn.disabled = !isValid;
        });

        searchInput.addEventListener('blur', function() {
            if (this.value.trim()) {
                validateInput();
            } else {
                clearValidation();
            }
        });

        // Prevent non-numeric input for Aadhaar and Mobile fields
        searchInput.addEventListener('keydown', function(e) {
            const type = getActiveSearchType();
            if (type === 'aadhaar' || type === 'mobile') {
                if (e.ctrlKey || e.metaKey || e.altKey) return;
                const allowedKeys = ['Backspace', 'Delete', 'Tab', 'ArrowLeft', 'ArrowRight', 'Home', 'End', 'Enter'];
                if (allowedKeys.includes(e.key)) return;
                if (e.key.length === 1 && !/^\d$/.test(e.key)) {
                    e.preventDefault();
                }
            }
        });

        searchInput.addEventListener('paste', function(e) {
            const type = getActiveSearchType();
            if (type === 'aadhaar' || type === 'mobile') {
                e.preventDefault();
                const pasteData = (e.clipboardData || window.clipboardData).getData('text');
                let sanitized = '';
                if (type === 'mobile') {
                    const normalized = normalizeIndianMobile(pasteData);
                    sanitized = normalized !== null ? normalized : pasteData.replace(/\D/g, '').slice(0, 10);
                } else {
                    sanitized = pasteData.replace(/\D/g, '').slice(0, 12);
                }
                searchInput.value = sanitized;
                searchInput.dispatchEvent(new Event('input', { bubbles: true }));
            }
        });

        // Form submit
        form.addEventListener('submit', handleSearch);
    }

    function sanitizeNumericInput(input) {
        const type = getActiveSearchType();
        if (type === 'aadhaar' || type === 'mobile') {
            const maxLen = searchConfigs[type].maxlength;
            const sanitized = input.value.replace(/\D/g, '').slice(0, maxLen);
            if (input.value !== sanitized) {
                input.value = sanitized;
            }
        }
    }

    function updateInputConfig(type) {
        const resolvedType = Object.prototype.hasOwnProperty.call(searchConfigs, type) ? type : 'aadhaar';
        const config = searchConfigs[resolvedType];

        // Preserve required indicator styling cleanly
        searchLabel.textContent = config.label + ' ';
        const requiredMark = document.createElement('span');
        requiredMark.className = 'text-danger';
        requiredMark.textContent = '*';
        searchLabel.appendChild(requiredMark);

        searchInput.value = '';
        searchInput.type = config.type;
        searchInput.placeholder = config.placeholder;
        searchInput.maxLength = config.maxlength;
        searchInput.inputMode = config.inputmode;
        searchInput.autocomplete = config.autocomplete;
        searchInput.setAttribute('data-type', resolvedType);

        if (config.patternAttr) {
            searchInput.setAttribute('pattern', config.patternAttr);
        } else {
            searchInput.removeAttribute('pattern');
        }

        const iconSpan = document.createElement('span');
        iconSpan.className = 'material-icons-round fs-5';
        iconSpan.textContent = config.icon;
        searchIcon.innerHTML = '';
        searchIcon.appendChild(iconSpan);

        // Always clear previous validation state and errors when switching modes
        clearValidation();
        continueBtn.disabled = true;
    }

    function validateInput(showRequiredMessage = false) {
        const type = getActiveSearchType();
        const config = searchConfigs[type];
        const value = searchInput.value.trim();

        if (!value) {
            if (showRequiredMessage) {
                showValidationError(config.requiredMessage);
            } else {
                clearValidation();
            }
            return false;
        }

        if (!config.pattern.test(value)) {
            showValidationError(config.validationMessage);
            return false;
        }

        clearValidation();
        return true;
    }

    function showValidationError(message) {
        searchInput.classList.remove('is-valid');
        searchInput.classList.add('is-invalid');
        searchInput.setAttribute('aria-invalid', 'true');
        searchInput.setCustomValidity(message);
        searchError.textContent = message;
    }

    function clearValidation() {
        searchInput.classList.remove('is-invalid', 'is-valid');
        searchInput.removeAttribute('aria-invalid');
        searchInput.setCustomValidity('');
        form.classList.remove('was-validated');
        searchError.textContent = '';
    }

    function updateContinueButtonState() {
        const value = searchInput.value.trim();
        if (!value) {
            continueBtn.disabled = true;
            return;
        }
        continueBtn.disabled = !validateInput(false);
    }

    function setLoading(isLoading) {
        if (isLoading) {
            continueBtn.disabled = true;
            continueBtnText.textContent = 'Searching...';
            continueSpinner.classList.remove('d-none');
        } else {
            updateContinueButtonState();
            continueBtnText.textContent = 'Continue';
            continueSpinner.classList.add('d-none');
        }
    }

    function hideResult() {
        resultContainer.classList.remove('show', 'success', 'error', 'warning');
        resultContainer.innerHTML = '';
    }

    function showResult(type, title, message, details = null, actions = []) {
        const typeClass = type === 'success' ? 'success' : type === 'error' ? 'error' : 'warning';
        const icons = {
            success: 'check_circle',
            error: 'error',
            warning: 'warning'
        };

        let html = `
            <div class="result-header">
                <span class="material-icons-round result-icon text-${typeClass === 'success' ? 'success' : typeClass === 'error' ? 'danger' : 'warning'}">${icons[typeClass]}</span>
                <strong class="result-title">${escapeHtml(title)}</strong>
            </div>
            <div class="result-details">${escapeHtml(message)}</div>
        `;

        if (details) {
            html += `<div class="result-details mt-2"><small>${details}</small></div>`;
        }

        if (actions.length > 0) {
            html += '<div class="result-actions">';
            actions.forEach(action => {
                html += `<a href="${escapeHtml(action.url)}" class="btn btn-${escapeHtml(action.style || 'primary')} btn-sm">${escapeHtml(action.text)}</a>`;
            });
            html += '</div>';
        }

        resultContainer.innerHTML = html;
        resultContainer.className = `landing-result-message ${typeClass} show`;
        resultContainer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    async function handleSearch(event) {
        event.preventDefault();

        if (!validateInput(true)) {
            searchInput.focus();
            return;
        }

        const searchBy = getActiveSearchType();
        const rawSearchValue = searchInput.value.trim();
        const searchValue = searchBy === 'mobile'
            ? (normalizeIndianMobile(rawSearchValue) || rawSearchValue)
            : rawSearchValue;

        setLoading(true);
        hideResult();

        try {
            const params = new URLSearchParams({
                search_by: searchBy,
                search_value: searchValue
            });

            const response = await fetch(`${findRegistrationUrl}?${params.toString()}`, {
                method: 'GET',
                headers: {
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json'
                }
            });

            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || 'Search failed. Please try again.');
            }

            handleSearchResult(data);

        } catch (error) {
            console.error('Search error:', error);
            showResult('error', 'Search Failed', error.message || 'An error occurred while searching. Please try again.');
        } finally {
            setLoading(false);
        }
    }

    function handleSearchResult(data) {
        const searchBy = searchBySelect.value;
        const rawSearchValue = searchInput.value.trim();
        const searchValue = searchBy === 'mobile'
            ? (normalizeIndianMobile(rawSearchValue) || rawSearchValue)
            : rawSearchValue;

        switch (data.case) {
            case 'submitted':
                // Application already submitted - show status
                const details = data.details || {};
                let detailHtml = '';
                if (details.status) detailHtml += `<strong>Status:</strong> ${escapeHtml(details.status)}<br>`;
                if (details.submission_date) detailHtml += `<strong>Submitted on:</strong> ${escapeHtml(details.submission_date)}<br>`;
                if (details.masked_aadhaar) detailHtml += `<strong>Aadhaar:</strong> ${escapeHtml(details.masked_aadhaar)}`;

                const submittedActions = searchBy === 'mobile'
                    ? []
                    : [{ text: 'Start New Registration', url: `${registrationUrl}?new=1`, style: 'outline-primary' }];
                showResult('warning', data.title, data.message, detailHtml, submittedActions);
                break;

            case 'multiple':
                // Multiple applications share this mobile number - do not open or expose details
                showResult('warning', data.title, data.message);
                break;

            case 'draft':
                // Draft found - redirect to form with app_id
                showResult('success', data.title, data.message, null, [
                    { text: 'Continue Registration', url: data.redirect_url, style: 'success' }
                ]);
                
                // Auto-redirect after 2 seconds
                setTimeout(() => {
                    window.location.href = data.redirect_url;
                }, 2000);
                break;

            case 'not_found':
                // No record found - redirect to new registration with prefill
                const valueToPrefill = searchBy === 'mobile'
                    ? (data.search_value || normalizeIndianMobile(searchValue) || searchValue)
                    : searchValue;
                let prefillParam;
                if (searchBy === 'aadhaar') {
                    prefillParam = `prefill_aadhaar=${encodeURIComponent(valueToPrefill)}`;
                } else if (searchBy === 'mobile') {
                    prefillParam = `prefill_mobile=${encodeURIComponent(valueToPrefill)}`;
                } else {
                    prefillParam = `prefill_email=${encodeURIComponent(valueToPrefill)}`;
                }
                const newRegUrl = `${registrationUrl}?new=1&${prefillParam}`;
                
                showResult('success', data.title, data.message, null, [
                    { text: 'Start New Registration', url: newRegUrl, style: 'success' }
                ]);
                
                // Auto-redirect after 2 seconds
                setTimeout(() => {
                    window.location.href = newRegUrl;
                }, 2000);
                break;

            default:
                showResult('error', 'Unexpected Response', 'Received an unexpected response from the server. Please try again.');
        }
    }

    // Initialize when DOM is ready
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();