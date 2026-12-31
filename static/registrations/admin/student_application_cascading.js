(function () {
    'use strict';

    function initAdminCascading($) {
        const stateEl = document.getElementById('id_state');
        const districtEl = document.getElementById('id_district');
        const programEl = document.getElementById('id_program_opting');
        const applyingQualEl = document.getElementById('id_applying_qualification');
        const eduLevelEl = document.getElementById('id_education_level');
        const eduBranchEl = document.getElementById('id_education_branch');
        const yearOfStudyEl = document.getElementById('id_year_of_study');
        const qualificationEl = document.getElementById('id_qualification');
        const institutionEl = document.getElementById('id_institution');
        const otherInstRow = document.querySelector('.form-row.field-other_institution, .field-other_institution');
        const trainingPartnerEl = document.getElementById('id_training_partner');
        const batchCodeEl = document.getElementById('id_batch_code');

        if (!stateEl && !programEl && !eduLevelEl && !institutionEl) {
            return;
        }

        function refreshSelect2(el) {
            if ($ && $.fn && $.fn.select2 && el && $(el).hasClass('select2-hidden-accessible')) {
                $(el).trigger('change.select2');
            }
        }

        function initSearchableSelects() {
            if (!($ && $.fn && $.fn.select2)) return;
            $('.admin-searchable-select').each(function () {
                if (!$(this).hasClass('select2-hidden-accessible')) {
                    $(this).select2({ width: '360px' });
                }
            });
        }

        function snapshotOptions(selectEl) {
            if (!selectEl) return [];
            return Array.from(selectEl.options).map(opt => ({
                value: opt.value,
                text: opt.text,
            }));
        }

        function rebuildSelect(selectEl, optionsList, selectedValue, placeholderText) {
            if (!selectEl) return;
            const prevVal = selectedValue !== undefined ? selectedValue : selectEl.value;
            selectEl.innerHTML = '';

            const blankOpt = document.createElement('option');
            blankOpt.value = '';
            blankOpt.textContent = placeholderText || '---------';
            selectEl.appendChild(blankOpt);

            const seenValues = new Set(['']);
            optionsList.forEach(item => {
                const val = String(item.value);
                if (!val || seenValues.has(val)) return;
                seenValues.add(val);
                const opt = document.createElement('option');
                opt.value = val;
                opt.textContent = item.text;
                if (prevVal && String(prevVal) === val) {
                    opt.selected = true;
                }
                selectEl.appendChild(opt);
            });

            // Preserve any existing saved value that is not in the filtered list
            if (prevVal && !seenValues.has(String(prevVal))) {
                const savedOpt = document.createElement('option');
                savedOpt.value = prevVal;
                savedOpt.textContent = prevVal + ' (Saved)';
                savedOpt.selected = true;
                selectEl.appendChild(savedOpt);
            }

            refreshSelect2(selectEl);
        }

        // 1. Institution "Other" toggle
        function toggleOtherInstitution() {
            if (!institutionEl || !otherInstRow) return;
            if (institutionEl.value === 'Other') {
                otherInstRow.style.display = '';
            } else {
                otherInstRow.style.display = 'none';
            }
        }
        if (institutionEl) {
            toggleOtherInstitution();
            $(institutionEl).on('change', toggleOtherInstitution);
        }

        // 2. State -> District cascading
        if (stateEl && districtEl) {
            $(stateEl).on('change', function () {
                const stateId = stateEl.value;
                const currentDistrict = districtEl.value;
                if (!stateId) {
                    rebuildSelect(districtEl, [], '', '---------');
                    return;
                }
                fetch('/api/districts/?state_id=' + encodeURIComponent(stateId))
                    .then(res => res.json())
                    .then(data => {
                        const opts = (Array.isArray(data) ? data : []).map(d => ({
                            value: String(d.id),
                            text: d.name,
                        }));
                        const stillValid = opts.some(o => o.value === String(currentDistrict));
                        rebuildSelect(districtEl, opts, stillValid ? currentDistrict : '', '---------');
                    })
                    .catch(err => console.error('Admin district load error:', err));
            });
        }

        // 3. Training Partner -> Batch Code auto-sync
        if (trainingPartnerEl && batchCodeEl) {
            $(trainingPartnerEl).on('change', function () {
                const tpId = trainingPartnerEl.value;
                if (!tpId) return;
                fetch('/api/get-batch-code/?training_partner_id=' + encodeURIComponent(tpId))
                    .then(res => res.json())
                    .then(data => {
                        if (data && data.success && data.batch_code) {
                            const exists = Array.from(batchCodeEl.options).some(o => o.value === data.batch_code);
                            if (!exists) {
                                const opt = document.createElement('option');
                                opt.value = data.batch_code;
                                opt.textContent = data.batch_code;
                                batchCodeEl.appendChild(opt);
                            }
                            batchCodeEl.value = data.batch_code;
                            refreshSelect2(batchCodeEl);
                        }
                    })
                    .catch(err => console.error('Admin batch code load error:', err));
            });
        }

        // 4. Load cascading config for Program -> Applying Qual & Education Level -> Branch / Year / Qualification
        const defaultApplyingQualOpts = snapshotOptions(applyingQualEl).filter(o => o.value);
        const defaultEduBranchOpts = snapshotOptions(eduBranchEl).filter(o => o.value);
        const defaultYearOfStudyOpts = snapshotOptions(yearOfStudyEl).filter(o => o.value);
        const defaultQualificationOpts = snapshotOptions(qualificationEl).filter(o => o.value);

        fetch('/admin/registrations/studentapplication/cascading-config/')
            .then(res => res.json())
            .then(cfg => {
                const eduConfig = cfg.education_config || {};
                const progMap = cfg.program_applying_qual_map || {};
                const qualStreamCourses = cfg.qualification_stream_courses || {};
                const allQuals = cfg.qualifications || [];

                function filterApplyingQual(preserve) {
                    if (!programEl || !applyingQualEl) return;
                    const opt = programEl.selectedIndex >= 0 ? programEl.options[programEl.selectedIndex] : null;
                    let norm = (opt && opt.value ? opt.text : '').trim().toLowerCase().replace(/\s+/g, ' ');
                    norm = norm.replace(/\s+and\s+/g, ' & ');

                    let mappedKey = null;
                    if (norm) {
                        if (progMap[norm]) {
                            mappedKey = norm;
                        } else {
                            mappedKey = Object.keys(progMap).find(k => norm.includes(k)) || null;
                        }
                    }

                    const targetOpts = mappedKey
                        ? progMap[mappedKey].map(o => ({ value: o.value, text: o.label }))
                        : defaultApplyingQualOpts;

                    const prevVal = applyingQualEl.value;
                    const isValid = prevVal && targetOpts.some(o => o.value === prevVal);
                    rebuildSelect(applyingQualEl, targetOpts, (preserve || isValid) ? prevVal : '', '---------');
                }

                function filterEducationCascades(preserve) {
                    if (!eduLevelEl) return;
                    const level = eduLevelEl.value;
                    const levelCfg = eduConfig[level];

                    // Education Branch (Stream of Qualification)
                    if (eduBranchEl) {
                        if (levelCfg && Array.isArray(levelCfg.branches)) {
                            const branchOpts = levelCfg.branches.map(b => ({ value: b, text: b }));
                            const prevBranch = eduBranchEl.value;
                            const valid = prevBranch && branchOpts.some(o => o.value === prevBranch);
                            rebuildSelect(eduBranchEl, branchOpts, (preserve || valid) ? prevBranch : '', '---------');
                        } else {
                            rebuildSelect(eduBranchEl, defaultEduBranchOpts, eduBranchEl.value, '---------');
                        }
                    }

                    // Year of Study
                    if (yearOfStudyEl) {
                        if (levelCfg && levelCfg.max_years) {
                            const labels = ['1st Year', '2nd Year', '3rd Year', '4th Year'];
                            const yearOpts = [];
                            for (let y = 1; y <= Number(levelCfg.max_years); y += 1) {
                                yearOpts.push({ value: String(y), text: labels[y - 1] || (y + ' Year') });
                            }
                            const prevYear = yearOfStudyEl.value;
                            const valid = prevYear && yearOpts.some(o => o.value === String(prevYear));
                            rebuildSelect(yearOfStudyEl, yearOpts, (preserve || valid) ? prevYear : '', '---------');
                        } else {
                            rebuildSelect(yearOfStudyEl, defaultYearOfStudyOpts, yearOfStudyEl.value, '---------');
                        }
                    }

                    // Masterdata Qualification FK (if filtered by level)
                    if (qualificationEl) {
                        const courseList = level ? qualStreamCourses[level] : null;
                        if (Array.isArray(courseList) && courseList.length > 0) {
                            const byName = new Map(allQuals.map(q => [q.name, q]));
                            const qualOpts = [];
                            courseList.forEach(name => {
                                const q = byName.get(name);
                                if (q) {
                                    qualOpts.push({ value: String(q.id), text: q.name });
                                }
                            });
                            const prevQual = qualificationEl.value;
                            const valid = prevQual && qualOpts.some(o => o.value === String(prevQual));
                            rebuildSelect(qualificationEl, qualOpts, (preserve || valid) ? prevQual : '', '---------');
                        } else {
                            rebuildSelect(qualificationEl, defaultQualificationOpts, qualificationEl.value, '---------');
                        }
                    }
                }

                if (programEl) {
                    $(programEl).on('change', function () {
                        filterApplyingQual(false);
                    });
                    filterApplyingQual(true);
                }

                if (eduLevelEl) {
                    $(eduLevelEl).on('change', function () {
                        filterEducationCascades(false);
                    });
                    filterEducationCascades(true);
                }
            })
            .catch(err => console.error('Admin cascading config load error:', err));

        initSearchableSelects();
    }

    document.addEventListener('DOMContentLoaded', function () {
        const jq = (window.django && window.django.jQuery) ? window.django.jQuery : window.jQuery;
        initAdminCascading(jq);
    });
})();
