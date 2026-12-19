import React, { useEffect, useMemo, useState } from 'react';
import { Button, Combobox, Field, InlineNotice, SuggestInput, Tag, Textarea, useToast } from '@dsh-web/ui';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import { DeptLeaderListPicker } from '../../shared/DeptLeaderListPicker.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';
import { displayCode, extractUnresolvedDepts } from '../../lib/helpers.js';
import { FREQ_OPTIONS } from '../../lib/status.js';

function calcAutoRows(text) {
    const s = String(text || '');
    const lineBreaks = (s.match(/\n/g) || []).length;
    const estLines = Math.ceil(s.length / 40) + lineBreaks;
    return Math.max(3, Math.min(12, estLines));
}

export function CandidateList({
    batchKey = '',
    candidates = [],
    onChange,
    depts = [],
    dictItems = [],
    personList = [],
    showLeadLeader = true,
    showIssueLeader = true,
    forceExpandIdx = null,
}) {
    const toast = useToast();
    const enabledDepts = useMemo(() => (depts || []).filter((d) => d.enabled !== false), [depts]);
    const deptsById = useMemo(() => {
        const m = {};
        for (const d of enabledDepts) m[Number(d.id)] = d;
        return m;
    }, [enabledDepts]);

    // 重点强调条目（一是/二是/三是/四是…，is_emphasis !== false）默认展开；其余子项（1. 2. …）默认折叠为仅显内容的缩略框 + 右外侧快捷删除
    const [expandedMap, setExpandedMap] = useState({});
    const [batchIssueLeaders, setBatchIssueLeaders] = useState([]);
    const [batchLeadLeaders, setBatchLeadLeaders] = useState([]);

    const syncBranchConfigs = (cand, nextBLeaders) => {
        if (!cand?.branch_configs || typeof cand.branch_configs !== 'object') {
            return cand?.branch_configs;
        }
        const nextCfg = { ...cand.branch_configs };
        for (const [k, ldrs] of Object.entries(nextBLeaders || {})) {
            const arr = Array.isArray(ldrs) ? ldrs.filter(Boolean) : [];
            if (nextCfg[k] && typeof nextCfg[k] === 'object') {
                nextCfg[k] = {
                    ...nextCfg[k],
                    lead_leaders: arr,
                    lead_leader: arr[0] || '',
                };
            }
        }
        return nextCfg;
    };

    useEffect(() => {
        setExpandedMap({});
    }, [batchKey]);

    useEffect(() => {
        if (candidates.length === 0) {
            setBatchIssueLeaders([]);
            setBatchLeadLeaders([]);
        }
        setExpandedMap((prev) => {
            const next = {};
            candidates.forEach((c, idx) => {
                if (Object.prototype.hasOwnProperty.call(prev, idx)) {
                    next[idx] = prev[idx];
                } else {
                    next[idx] = c?.is_emphasis !== false;
                }
            });
            return next;
        });
    }, [candidates.length, batchKey]);

    useEffect(() => {
        const targetIdx =
            forceExpandIdx && typeof forceExpandIdx === 'object'
                ? forceExpandIdx.idx
                : forceExpandIdx;
        if (targetIdx != null && targetIdx >= 0) {
            setExpandedMap((prev) => ({ ...prev, [targetIdx]: true }));
            if (typeof document !== 'undefined') {
                setTimeout(() => {
                    const el = document.querySelector(`[data-testid="sup-cand-card-${targetIdx}"]`);
                    el?.scrollIntoView?.({ behavior: 'smooth', block: 'center' });
                }, 40);
            }
        }
    }, [forceExpandIdx]);

    const hasSubItems = useMemo(
        () => candidates.some((c) => c?.is_emphasis === false),
        [candidates],
    );

    const allExpanded = useMemo(
        () => candidates.every((c, idx) => (expandedMap[idx] ?? (c?.is_emphasis !== false))),
        [candidates, expandedMap],
    );

    const setAllExpanded = (flag) => {
        const next = {};
        candidates.forEach((c, idx) => {
            next[idx] = flag ? true : c?.is_emphasis !== false;
        });
        setExpandedMap(next);
    };

    const toggleExpand = (idx, curVal) => {
        setExpandedMap((prev) => ({ ...prev, [idx]: !curVal }));
    };

    const l1Suggestions = useMemo(
        () => [...new Set((dictItems || []).map((d) => d.l1_name).filter(Boolean))],
        [dictItems],
    );

    const updateAt = (idx, patch) => {
        const next = candidates.map((c, i) => (i === idx ? { ...c, ...patch } : c));
        onChange(next);
    };

    const removeAt = (idx) => {
        setExpandedMap((prev) => {
            const next = {};
            let dst = 0;
            for (let i = 0; i < candidates.length; i += 1) {
                if (i === idx) continue;
                next[dst] = prev[i] ?? (candidates[i]?.is_emphasis !== false);
                dst += 1;
            }
            return next;
        });
        onChange(candidates.filter((_, i) => i !== idx));
    };

    const addDeptToCandidate = (idx, cand, kind, did) => {
        const bLeaders = { ...(cand.branch_leaders || {}) };
        const key = String(did);
        const ilSet = new Set(cand.issue_leaders || []);
        if (!Object.prototype.hasOwnProperty.call(bLeaders, key)) {
            const defLdr = deptsById[did]?.roles?.leader;
            bLeaders[key] = defLdr && !ilSet.has(defLdr) ? [defLdr] : [];
        }
        if (kind === 'resp') {
            const curResp = (cand.resp_dept_ids || []).map(Number);
            const nextResp = curResp.includes(did) ? curResp : [...curResp, did];
            const nextCoop = (cand.coop_dept_ids || []).map(Number).filter((x) => x !== did);
            const { badResp: curBadResp } = extractUnresolvedDepts(cand);
            updateAt(idx, {
                resp_dept_ids: nextResp,
                coop_dept_ids: nextCoop,
                branch_leaders: bLeaders,
                dept_names: undefined,
                ...(curBadResp.length <= 1 ? { unresolved_resp_depts: [] } : {}),
            });
        } else {
            const curResp = (cand.resp_dept_ids || []).map(Number);
            if (curResp.includes(did)) return;
            const curCoop = (cand.coop_dept_ids || []).map(Number);
            const nextCoop = curCoop.includes(did) ? curCoop : [...curCoop, did];
            const { badCoop: curBadCoop } = extractUnresolvedDepts(cand);
            updateAt(idx, {
                coop_dept_ids: nextCoop,
                branch_leaders: bLeaders,
                assist_names: undefined,
                ...(curBadCoop.length <= 1 ? { unresolved_coop_depts: [] } : {}),
            });
        }
    };

    const removeDeptFromCandidate = (idx, cand, kind, did) => {
        const bLeaders = { ...(cand.branch_leaders || {}) };
        delete bLeaders[String(did)];
        delete bLeaders[did];
        if (kind === 'resp') {
            updateAt(idx, {
                resp_dept_ids: (cand.resp_dept_ids || []).map(Number).filter((x) => x !== did),
                branch_leaders: bLeaders,
                dept_names: undefined,
            });
        } else {
            updateAt(idx, {
                coop_dept_ids: (cand.coop_dept_ids || []).map(Number).filter((x) => x !== did),
                branch_leaders: bLeaders,
                assist_names: undefined,
            });
        }
    };

    const updateCandDeptLeaders = (idx, cand, did, nextLdrs) => {
        const bLeaders = { ...(cand.branch_leaders || {}) };
        bLeaders[String(did)] = nextLdrs || [];
        const customDepts = { ...(cand._lead_custom_depts || {}), [String(did)]: true };
        const patch = {
            branch_leaders: bLeaders,
            _lead_custom_depts: customDepts,
            leader_pair_warning: '',
        };
        const syncedCfg = syncBranchConfigs(cand, bLeaders);
        if (syncedCfg) patch.branch_configs = syncedCfg;
        updateAt(idx, patch);
    };

    const updateCandIssueLeaders = (idx, cand, nextIlsRaw) => {
        const nextIls = nextIlsRaw || [];
        const ilSet = new Set(nextIls);
        const bLeaders = { ...(cand.branch_leaders || {}) };
        const customDepts = cand._lead_custom_depts || {};
        for (const rawDid of cand.resp_dept_ids || []) {
            const did = Number(rawDid);
            const key = String(did);
            const cur = (bLeaders[key] || []).filter((u) => !ilSet.has(u));
            if (!customDepts[key] && cur.length === 0) {
                const defLdr = deptsById[did]?.roles?.leader;
                bLeaders[key] = defLdr && !ilSet.has(defLdr) ? [defLdr] : [];
            } else {
                bLeaders[key] = cur;
            }
        }
        const patch = {
            issue_leaders: nextIls,
            _issue_custom: true,
            branch_leaders: bLeaders,
            leader_pair_warning: '',
        };
        const syncedCfg = syncBranchConfigs(cand, bLeaders);
        if (syncedCfg) patch.branch_configs = syncedCfg;
        updateAt(idx, patch);
    };

    const applyBatchLeadersToAll = ({ applyIssue = false, applyLead = false }) => {
        if (!candidates.length) return;
        const next = candidates.map((cand) => {
            const nextIls = applyIssue ? [...batchIssueLeaders] : [...(cand.issue_leaders || [])];
            const ilSet = new Set(nextIls);
            const bLeaders = { ...(cand.branch_leaders || {}) };
            const customDepts = { ...(cand._lead_custom_depts || {}) };
            for (const rawDid of cand.resp_dept_ids || []) {
                const did = Number(rawDid);
                const key = String(did);
                if (applyLead) {
                    bLeaders[key] = (batchLeadLeaders || []).filter((u) => !ilSet.has(u));
                    customDepts[key] = true;
                } else if (applyIssue) {
                    const cur = (bLeaders[key] || []).filter((u) => !ilSet.has(u));
                    if (!customDepts[key] && cur.length === 0) {
                        const defLdr = deptsById[did]?.roles?.leader;
                        bLeaders[key] = defLdr && !ilSet.has(defLdr) ? [defLdr] : [];
                    } else {
                        bLeaders[key] = cur;
                    }
                }
            }
            const syncedCfg = syncBranchConfigs(cand, bLeaders);
            return {
                ...cand,
                issue_leaders: nextIls,
                ...(applyIssue ? { _issue_custom: true, leader_pair_warning: '' } : {}),
                branch_leaders: bLeaders,
                ...(syncedCfg ? { branch_configs: syncedCfg } : {}),
                _lead_custom_depts: customDepts,
                ...(applyLead ? { leader_pair_warning: '' } : {}),
            };
        });
        onChange(next);
        toast?.(
            applyIssue
                ? `已将所选任务下达领导应用至全部 ${candidates.length} 项候选事项`
                : `已将所选牵头领导应用至全部 ${candidates.length} 项候选事项`,
        );
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }} data-testid="sup-import-candidates">
            {candidates.length > 1 && (showIssueLeader || showLeadLeader) ? (
                <div className="sup-section-card" data-testid="sup-cand-batch-leaders">
                    <div className="q-section-head">
                        <span className="q-section-title">批量设置领导（一键应用到全部 {candidates.length} 项）</span>
                    </div>
                    <div className="sup-kv-grid">
                        {showIssueLeader ? (
                            <Field label="批量设置任务下达领导">
                                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <SerialLeaderPicker
                                            users={personList}
                                            value={batchIssueLeaders}
                                            onChange={setBatchIssueLeaders}
                                            placeholder="选择后一键应用到全部待入库事项"
                                            testId="sup-cand-batch-issue-picker"
                                        />
                                    </div>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        style={{ height: 34, flexShrink: 0 }}
                                        disabled={!batchIssueLeaders.length}
                                        onClick={() => applyBatchLeadersToAll({ applyIssue: true })}
                                        data-testid="sup-cand-batch-issue-apply"
                                    >
                                        应用到全部
                                    </Button>
                                </div>
                            </Field>
                        ) : null}
                        {showLeadLeader ? (
                            <Field label="批量设置分管 / 牵头领导">
                                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-start' }}>
                                    <div style={{ flex: 1, minWidth: 0 }}>
                                        <SerialLeaderPicker
                                            users={personList}
                                            value={batchLeadLeaders}
                                            onChange={setBatchLeadLeaders}
                                            placeholder="选择后统一写入全部主办支线牵头领导"
                                            testId="sup-cand-batch-lead-picker"
                                        />
                                    </div>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        style={{ height: 34, flexShrink: 0 }}
                                        disabled={!batchLeadLeaders.length}
                                        onClick={() => applyBatchLeadersToAll({ applyLead: true })}
                                        data-testid="sup-cand-batch-lead-apply"
                                    >
                                        应用到全部
                                    </Button>
                                </div>
                            </Field>
                        ) : null}
                    </div>
                </div>
            ) : null}
            {hasSubItems ? (
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                    <span className="q-subtle">
                        纪要开头重点部署条目默认展开核对；其余分节子项缩略展示任务原文，可点击展开编辑或直接点右侧「删除」移除
                    </span>
                    <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setAllExpanded(!allExpanded)}
                        data-testid="sup-cand-toggle-all"
                    >
                        {allExpanded ? '仅展开重点条目' : '展开全部子项'}
                    </Button>
                </div>
            ) : null}

            {candidates.map((cand, idx) => {
                const isExpanded = expandedMap[idx] ?? (cand?.is_emphasis !== false);
                const { badResp, badCoop, badAll: badDepts } = extractUnresolvedDepts(cand);
                const l2Subset = cand.l1_name
                    ? (dictItems || []).filter((d) => d.l1_name === cand.l1_name)
                    : dictItems || [];
                const l2Suggestions = [...new Set(l2Subset.map((d) => d.l2_name).filter(Boolean))];
                const l3Subset = cand.l2_name
                    ? l2Subset.filter((d) => d.l2_name === cand.l2_name)
                    : l2Subset;
                const l3Suggestions = [...new Set(l3Subset.map((d) => d.l3_name).filter(Boolean))];
                const shownCode = displayCode(cand);

                // 非重点条目默认缩略框：左为纯原文缩略框，右外侧独立放置显眼「删除」按钮方便一键移除
                if (!isExpanded) {
                    return (
                        <div
                            key={idx}
                            className="sup-cand-compact-wrap sup-stagger-item"
                            style={{ '--sup-i': idx }}
                            data-testid={`sup-cand-compact-wrap-${idx}`}
                        >
                            <div
                                className="sup-cand-compact sup-card-interactive"
                                role="button"
                                tabIndex={0}
                                data-testid={`sup-cand-compact-${idx}`}
                                onClick={() => toggleExpand(idx, false)}
                                onKeyDown={(e) => {
                                    if (e.key === 'Enter' || e.key === ' ') {
                                        e.preventDefault();
                                        toggleExpand(idx, false);
                                    }
                                }}
                            >
                                <div className="sup-cand-compact__text">{cand.title || '（空内容，点击展开填写）'}</div>
                            </div>
                            <Button
                                size="sm"
                                variant="danger"
                                icon="trash"
                                onClick={() => removeAt(idx)}
                                data-testid={`sup-cand-del-${idx}`}
                            >
                                删除
                            </Button>
                        </div>
                    );
                }

                return (
                    <div
                        key={idx}
                        className="sup-branch-card sup-card-interactive sup-stagger-item"
                        style={{ '--sup-i': idx }}
                        data-testid={`sup-cand-card-${idx}`}
                    >
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                <span style={{ fontWeight: 600 }}>事项 #{idx + 1}</span>
                                {cand.code ? (
                                    <Tag>{`命中已有编号 ${shownCode}（原地更新）`}</Tag>
                                ) : cand.is_emphasis === false ? (
                                    <Tag>分节子项</Tag>
                                ) : (
                                    <Tag>重点部署</Tag>
                                )}
                            </div>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                                {cand.is_emphasis === false ? (
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        onClick={() => toggleExpand(idx, true)}
                                    >
                                        收起缩略
                                    </Button>
                                ) : null}
                                <Button
                                    size="sm"
                                    variant="danger"
                                    icon="trash"
                                    onClick={() => removeAt(idx)}
                                    data-testid={`sup-cand-del-${idx}`}
                                >
                                    删除
                                </Button>
                            </div>
                        </div>

                        {badDepts.length > 0 ? (
                            <InlineNotice
                                tone="warn"
                                title={`存在未识别的外部或未知单位：${badDepts.join('、')}`}
                                testId={`sup-cand-unknown-notice-${idx}`}
                            >
                                请在下方主办或配合部门下拉框中改选本单位合法部门，或点击未知单位胶囊右侧关闭按钮移除后方可发布。
                            </InlineNotice>
                        ) : null}

                        {cand.leader_pair_warning ? (
                            <InlineNotice
                                tone="warn"
                                title="牵头领导与主办部门对应提醒"
                                testId={`sup-cand-pair-warn-${idx}`}
                            >
                                {cand.leader_pair_warning}
                            </InlineNotice>
                        ) : null}

                        <Field label="任务内容（纪要原文完整保留）" required>
                            <Textarea
                                rows={calcAutoRows(cand.title)}
                                value={cand.title || ''}
                                onChange={(e) => updateAt(idx, { title: e.target.value })}
                            />
                        </Field>

                        <div className="sup-kv-grid">
                            <Field label="Ⅰ级分类">
                                <SuggestInput
                                    options={l1Suggestions}
                                    value={cand.l1_name || ''}
                                    onChange={(val) => updateAt(idx, { l1_name: val })}
                                    placeholder="选择或输入Ⅰ级分类"
                                    testId={`sup-cand-l1-${idx}`}
                                />
                            </Field>
                            <Field label="Ⅱ级分类">
                                <SuggestInput
                                    options={l2Suggestions}
                                    value={cand.l2_name || ''}
                                    onChange={(val) => updateAt(idx, { l2_name: val })}
                                    placeholder="选择或输入Ⅱ级分类"
                                    testId={`sup-cand-l2-${idx}`}
                                />
                            </Field>
                            <Field label="Ⅲ级分类">
                                <SuggestInput
                                    options={l3Suggestions}
                                    value={cand.l3_name || ''}
                                    onChange={(val) => updateAt(idx, { l3_name: val })}
                                    placeholder="选择或输入Ⅲ级分类"
                                    testId={`sup-cand-l3-${idx}`}
                                />
                            </Field>
                        </div>

                        <div
                            className="sup-kv-grid"
                            style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}
                        >
                            {showIssueLeader ? (
                                <Field label="任务下达领导" required>
                                    <SerialLeaderPicker
                                        users={personList}
                                        value={cand.issue_leaders || []}
                                        onChange={(v) => updateCandIssueLeaders(idx, cand, v)}
                                        placeholder="手动选择任务下达领导"
                                        testId={`sup-cand-issue-${idx}`}
                                    />
                                </Field>
                            ) : null}
                            <Field label="任务下达时间">
                                <DatePickerCn
                                    value={cand.assign_date || ''}
                                    onChange={(v) => updateAt(idx, { assign_date: v })}
                                />
                            </Field>
                            <Field label="完成时限">
                                <DatePickerCn
                                    value={cand.deadline || ''}
                                    onChange={(v) => updateAt(idx, { deadline: v })}
                                />
                            </Field>
                            <Field label="反馈频率">
                                <Combobox
                                    value={cand.feedback_freq || 'weekly'}
                                    onChange={(v) => updateAt(idx, { feedback_freq: v || 'weekly' })}
                                    options={FREQ_OPTIONS}
                                    testId={`sup-cand-freq-${idx}`}
                                />
                            </Field>
                        </div>

                        <Field label="完成标准（可选，系统将后台隐式提取阶段节点）">
                            <Textarea
                                rows={2}
                                value={cand.standard || ''}
                                onChange={(e) => updateAt(idx, { standard: e.target.value })}
                                placeholder="可选填写量化完成标准…"
                            />
                        </Field>

                        <Field label="主办部门（选入后自动建议牵头领导，可留空或修改）" required>
                            <DeptLeaderListPicker
                                kindLabel="主办"
                                selectedIds={cand.resp_dept_ids || []}
                                excludeUsers={cand.issue_leaders || []}
                                depts={enabledDepts}
                                personList={personList}
                                branchLeaders={cand.branch_leaders || {}}
                                showLeader={showLeadLeader}
                                placeholder="点击下拉添加主办部门…"
                                onAddDept={(did) => addDeptToCandidate(idx, cand, 'resp', did)}
                                onRemoveDept={(did) => removeDeptFromCandidate(idx, cand, 'resp', did)}
                                onChangeLeaders={(did, v) => updateCandDeptLeaders(idx, cand, did, v)}
                                testIdPrefix={`sup-cand-resp-${idx}`}
                            />
                            {badResp.length > 0 ? (
                                <div className="sup-unknown-tags" data-testid={`sup-cand-unknown-resp-${idx}`}>
                                    {badResp.map((u) => (
                                        <Tag
                                            key={u}
                                            icon="alert"
                                            className="sup-unknown-tag"
                                            onRemove={() =>
                                                updateAt(idx, {
                                                    unresolved_resp_depts: badResp.filter((x) => x !== u),
                                                })
                                            }
                                        >
                                            {`未知主办：${u}`}
                                        </Tag>
                                    ))}
                                </div>
                            ) : null}
                        </Field>

                        <Field label="配合部门（仅展示，不触发线上流转）">
                            <DeptLeaderListPicker
                                kindLabel="配合"
                                selectedIds={cand.coop_dept_ids || []}
                                excludeIds={cand.resp_dept_ids || []}
                                depts={enabledDepts}
                                personList={personList}
                                branchLeaders={{}}
                                showLeader={false}
                                placeholder="可选添加配合部门…"
                                onAddDept={(did) => addDeptToCandidate(idx, cand, 'coop', did)}
                                onRemoveDept={(did) => removeDeptFromCandidate(idx, cand, 'coop', did)}
                                testIdPrefix={`sup-cand-coop-${idx}`}
                            />
                            {badCoop.length > 0 ? (
                                <div className="sup-unknown-tags" data-testid={`sup-cand-unknown-coop-${idx}`}>
                                    {badCoop.map((u) => (
                                        <Tag
                                            key={u}
                                            icon="alert"
                                            className="sup-unknown-tag"
                                            onRemove={() =>
                                                updateAt(idx, {
                                                    unresolved_coop_depts: badCoop.filter((x) => x !== u),
                                                })
                                            }
                                        >
                                            {`未知配合：${u}`}
                                        </Tag>
                                    ))}
                                </div>
                            ) : null}
                        </Field>
                    </div>
                );
            })}
        </div>
    );
}
