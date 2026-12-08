// 新建督办任务抽屉：承办部门行列表 1 对 1 绑定本中心分管领导、纯中文日期选择、按支线预填执行人/时限/完成标准
import React, { useEffect, useMemo, useState } from 'react';
import {
    Button,
    CollapseBox,
    Combobox,
    Drawer,
    Field,
    Icon,
    IconButton,
    Input,
    PersonPicker,
    SuggestInput,
    Tag,
    Textarea,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { confirmDiscardDirty } from '../../lib/helpers.js';
import { FREQ_OPTIONS, todayIsoCn } from '../../lib/status.js';
import { DateInputCn, DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import { DeptLeaderListPicker } from '../../shared/DeptLeaderListPicker.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';
import { CustomFieldsGrid } from '../task/CustomFieldsGrid.jsx';

export function CreateDrawer({ open, initialCategoryId, onClose, onSwitchImport }) {
    const { cats, depts, dictItems, personList, reload } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);
    const defaultCatId = initialCategoryId || enabledCats[0]?.id || '';

    const [dirty, setDirty] = useState(false);
    const [busy, setBusy] = useState(false);
    const [categoryId, setCategoryId] = useState(String(defaultCatId));

    useEffect(() => {
        if (!categoryId && defaultCatId) {
            setCategoryId(String(defaultCatId));
        }
    }, [categoryId, defaultCatId]);

    const [title, setTitle] = useState('');
    const [l1, setL1] = useState('');
    const [l2, setL2] = useState('');
    const [l3, setL3] = useState('');
    const [assignDate, setAssignDate] = useState(todayIsoCn());
    const [deadline, setDeadline] = useState('');
    const [respIds, setRespIds] = useState([]);
    const [coopIds, setCoopIds] = useState([]);
    const [branchConfigs, setBranchConfigs] = useState({});
    const [showAdvancedPrefill, setShowAdvancedPrefill] = useState(false);
    const [issueLeaders, setIssueLeaders] = useState([]);
    const [extra, setExtra] = useState({});

    const activeCat = useMemo(
        () => enabledCats.find((c) => String(c.id) === String(categoryId)) || enabledCats[0] || {},
        [enabledCats, categoryId],
    );
    const catFields = activeCat.config?.fields || {};
    const customFields = activeCat.config?.custom_fields || [];
    const defaultFreq = activeCat.config?.default_freq || 'weekly';

    const enabledDepts = useMemo(() => (depts || []).filter((d) => d.enabled !== false), [depts]);
    const deptsById = useMemo(() => {
        const m = {};
        for (const d of enabledDepts) m[d.id] = d;
        return m;
    }, [enabledDepts]);

    const getDefaultLeaders = (did, curIssueLeaders = issueLeaders) => {
        const ldr = deptsById[did]?.roles?.leader;
        const ilSet = new Set(curIssueLeaders || []);
        return ldr && !ilSet.has(ldr) ? [ldr] : [];
    };

    const ensureBranchCfg = (prevMap, did, curIssueLeaders = issueLeaders) => {
        if (prevMap[did]) return prevMap;
        return {
            ...prevMap,
            [did]: {
                lead_leaders: getDefaultLeaders(did, curIssueLeaders),
                lead_custom: false,
                executor: '',
                deadline: '',
                freq: defaultFreq,
                standard: '',
            },
        };
    };

    const updateBranchCfg = (did, patch) => {
        setDirty(true);
        setBranchConfigs((prev) => ({
            ...prev,
            [did]: {
                ...(prev[did] || {
                    lead_leaders: getDefaultLeaders(did),
                    lead_custom: false,
                    executor: '',
                    deadline: '',
                    freq: defaultFreq,
                    standard: '',
                }),
                ...patch,
            },
        }));
    };

    const handleIssueLeadersChange = (nextIlsRaw) => {
        const nextIls = nextIlsRaw || [];
        const ilSet = new Set(nextIls);
        setIssueLeaders(nextIls);
        setDirty(true);
        setBranchConfigs((prev) => {
            const next = { ...prev };
            for (const did of respIds) {
                const curCfg = next[did];
                if (!curCfg) continue;
                const filtered = (curCfg.lead_leaders || []).filter((u) => !ilSet.has(u));
                if (!curCfg.lead_custom && filtered.length === 0) {
                    const ldr = deptsById[did]?.roles?.leader;
                    next[did] = {
                        ...curCfg,
                        lead_leaders: ldr && !ilSet.has(ldr) ? [ldr] : [],
                    };
                } else if (filtered.length !== (curCfg.lead_leaders || []).length) {
                    next[did] = { ...curCfg, lead_leaders: filtered };
                }
            }
            return next;
        });
    };

    const branchLeadersMap = useMemo(() => {
        const m = {};
        for (const did of [...respIds, ...coopIds]) {
            m[String(did)] = branchConfigs[did]?.lead_leaders ?? getDefaultLeaders(did);
        }
        return m;
    }, [branchConfigs, coopIds, respIds, deptsById]);

    const l1Suggestions = useMemo(
        () => [...new Set((dictItems || []).map((d) => d.l1_name).filter(Boolean))],
        [dictItems],
    );
    const l2Suggestions = useMemo(() => {
        const subset = l1 ? (dictItems || []).filter((d) => d.l1_name === l1) : dictItems || [];
        return [...new Set(subset.map((d) => d.l2_name).filter(Boolean))];
    }, [dictItems, l1]);
    const l3Suggestions = useMemo(() => {
        let subset = l1 ? (dictItems || []).filter((d) => d.l1_name === l1) : dictItems || [];
        if (l2) subset = subset.filter((d) => d.l2_name === l2);
        return [...new Set(subset.map((d) => d.l3_name).filter(Boolean))];
    }, [dictItems, l1, l2]);

    const addRespDept = (did) => {
        setDirty(true);
        setRespIds((prev) => (prev.includes(did) ? prev : [...prev, did]));
        setCoopIds((c) => c.filter((x) => x !== did));
        setBranchConfigs((bc) => ensureBranchCfg(bc, did));
    };

    const removeRespDept = (did) => {
        setDirty(true);
        setRespIds((prev) => prev.filter((x) => x !== did));
    };

    const addCoopDept = (did) => {
        if (respIds.includes(did)) return;
        setDirty(true);
        setCoopIds((prev) => (prev.includes(did) ? prev : [...prev, did]));
        setBranchConfigs((bc) => ensureBranchCfg(bc, did));
    };

    const removeCoopDept = (did) => {
        setDirty(true);
        setCoopIds((prev) => prev.filter((x) => x !== did));
    };

    const handleSubmit = async (e) => {
        if (e) e.preventDefault();
        if (!categoryId) {
            toast?.('请选择任务类别', 'danger');
            return;
        }
        if (!title.trim()) {
            toast?.('请填写任务内容', 'danger');
            return;
        }
        if (catFields.issue_leader !== false && (!issueLeaders || issueLeaders.length === 0)) {
            toast?.('请选择任务下达领导', 'danger');
            return;
        }
        if (respIds.length === 0) {
            toast?.('请至少选择一个主办部门', 'danger');
            return;
        }
        for (const cf of customFields) {
            if (cf.required && (extra[cf.key] == null || String(extra[cf.key]).trim() === '')) {
                toast?.(`请填写必填字段「${cf.label}」`, 'danger');
                return;
            }
        }

        const branchConfigsPayload = {};
        const branchLeadersPayload = {};
        const buildSpec = (did, isResp) => {
            const cfg = branchConfigs[did] || {};
            if (!isResp) {
                branchLeadersPayload[String(did)] = [];
                branchConfigsPayload[String(did)] = {
                    lead_leaders: [],
                    executor: cfg.executor || '',
                };
                return {
                    dept_id: did,
                    ...(cfg.executor ? { executor: cfg.executor } : {}),
                };
            }
            const leadList =
                catFields.lead_leader !== false
                    ? (cfg.lead_leaders !== undefined ? cfg.lead_leaders : getDefaultLeaders(did))
                    : [];
            const cleanMs = (cfg.milestones || [])
                .filter((m) => String(m?.title || '').trim())
                .map((m, idx) => ({
                    id: m.id || `m${idx + 1}`,
                    title: String(m.title || '').trim(),
                    due_date: m.due_date || '',
                    done: false,
                }));
            branchLeadersPayload[String(did)] = leadList;
            branchConfigsPayload[String(did)] = {
                lead_leaders: leadList,
                executor: cfg.executor || '',
                deadline: cfg.deadline || '',
                freq: cfg.freq || defaultFreq,
                standard: catFields.standard !== false ? (cfg.standard || '').trim() : '',
                ...(cleanMs.length > 0 ? { milestones: cleanMs } : {}),
            };
            return {
                dept_id: did,
                ...(catFields.lead_leader !== false ? { lead_leaders: leadList } : {}),
                ...(cfg.executor ? { executor: cfg.executor } : {}),
                ...(cfg.deadline ? { deadline: cfg.deadline } : {}),
                ...(cfg.freq ? { freq: cfg.freq } : {}),
                ...(catFields.standard !== false && cfg.standard?.trim()
                    ? { standard: cfg.standard.trim() }
                    : {}),
                ...(cleanMs.length > 0 ? { milestones: cleanMs } : {}),
            };
        };

        const respSpecs = respIds.map((did) => buildSpec(did, true));
        const coopSpecs = coopIds.map((did) => buildSpec(did, false));

        setBusy(true);
        try {
            const res = await supApi('/tasks', {
                method: 'POST',
                body: {
                    category_id: Number(categoryId),
                    title: title.trim(),
                    l1_name: l1.trim(),
                    l2_name: l2.trim(),
                    l3_name: l3.trim(),
                    assign_date: assignDate,
                    deadline,
                    resp_dept_ids: respIds,
                    coop_dept_ids: coopIds,
                    resp_depts: respSpecs,
                    coop_depts: coopSpecs,
                    branch_configs: branchConfigsPayload,
                    branch_leaders: branchLeadersPayload,
                    issue_leaders: issueLeaders,
                    _issue_leaders_explicit: true,
                    included: true,
                    extra,
                },
            });
            setDirty(false);
            toast?.(`已立项发布（编号 ${res.display_code || res.code}）`);
            await reload();
            onClose();
        } catch (err) {
            toast?.(err.message || '新建任务失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const selectedBranches = [
        ...respIds.map((did) => ({ did, tag: '主办' })),
        ...coopIds.map((did) => ({ did, tag: '配合' })),
    ];

    const requestDiscard = (action) => confirmDiscardDirty(dirty, confirm, action);

    return (
        <Drawer
            open={open}
            size="l"
            title="新建督办任务"
            dirty={dirty}
            onClose={onClose}
            tools={
                onSwitchImport ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        icon="upload"
                        onClick={() => requestDiscard(() => onSwitchImport(Number(categoryId) || null))}
                    >
                        从纪要或台账导入
                    </Button>
                ) : null
            }
            footer={
                <>
                    <Button variant="ghost" onClick={() => requestDiscard(onClose)}>取消</Button>
                    <Button
                        variant="primary"
                        busy={busy}
                        onClick={handleSubmit}
                        data-testid="sup-create-submit"
                    >
                        立项发布
                    </Button>
                </>
            }
            testId="sup-create-drawer"
        >
            <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                <div className="sup-kv-grid">
                    <Field label="任务类别" required>
                        <Combobox
                            value={categoryId}
                            onChange={(v) => {
                                setCategoryId(v);
                                setDirty(true);
                            }}
                            options={enabledCats.map((c) => ({ value: String(c.id), label: c.name }))}
                            testId="sup-create-cat"
                        />
                    </Field>
                    {catFields.assign_date !== false ? (
                        <Field label="交办时间">
                            <DatePickerCn
                                value={assignDate}
                                onChange={(v) => {
                                    setAssignDate(v);
                                    setDirty(true);
                                }}
                                testId="sup-create-assign-date"
                            />
                        </Field>
                    ) : null}
                    <Field label="整单完成时限（可选，或由承办支线确认）">
                        <DatePickerCn
                            value={deadline}
                            onChange={(v) => {
                                setDeadline(v);
                                setDirty(true);
                            }}
                            testId="sup-create-deadline"
                        />
                    </Field>
                </div>

                {catFields.l1_l2_l3 !== false ? (
                    <div className="sup-kv-grid">
                        <Field label="Ⅰ级分类">
                            <SuggestInput
                                options={l1Suggestions}
                                value={l1}
                                onChange={(val) => {
                                    setL1(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅰ级分类"
                                testId="sup-create-l1"
                            />
                        </Field>
                        <Field label="Ⅱ级分类">
                            <SuggestInput
                                options={l2Suggestions}
                                value={l2}
                                onChange={(val) => {
                                    setL2(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅱ级分类"
                                testId="sup-create-l2"
                            />
                        </Field>
                        <Field label="Ⅲ级分类（可选）">
                            <SuggestInput
                                options={l3Suggestions}
                                value={l3}
                                onChange={(val) => {
                                    setL3(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅲ级分类"
                                testId="sup-create-l3"
                            />
                        </Field>
                    </div>
                ) : null}

                <Field label="任务内容" required>
                    <Textarea
                        rows={4}
                        value={title}
                        onChange={(e) => {
                            setTitle(e.target.value);
                            setDirty(true);
                        }}
                        placeholder="请填写明确、独立的督办事项内容…"
                        data-testid="sup-create-title"
                    />
                </Field>

                {catFields.issue_leader !== false ? (
                    <Field label="任务下达领导" required>
                        <SerialLeaderPicker
                            users={personList}
                            value={issueLeaders}
                            onChange={handleIssueLeadersChange}
                            placeholder="手动选择任务下达领导"
                            testId="sup-create-issue-leaders"
                        />
                    </Field>
                ) : null}

                <Field label="主办部门（选入后自动建议牵头领导，可留空或修改）" required>
                    <DeptLeaderListPicker
                        kindLabel="主办"
                        selectedIds={respIds}
                        excludeUsers={issueLeaders}
                        depts={enabledDepts}
                        personList={personList}
                        branchLeaders={branchLeadersMap}
                        showLeader={catFields.lead_leader !== false}
                        placeholder="点击下拉添加主办部门…"
                        onAddDept={addRespDept}
                        onRemoveDept={removeRespDept}
                        onChangeLeaders={(did, v) => updateBranchCfg(did, { lead_leaders: v, lead_custom: true })}
                        testIdPrefix="sup-create-resp"
                    />
                </Field>

                {catFields.coop_depts !== false ? (
                    <Field label="配合部门（可选，仅下达配合人员知晓协同）">
                        <DeptLeaderListPicker
                            kindLabel="配合"
                            selectedIds={coopIds}
                            excludeIds={respIds}
                            depts={enabledDepts}
                            personList={personList}
                            branchLeaders={{}}
                            showLeader={false}
                            placeholder="可选添加配合部门…"
                            onAddDept={addCoopDept}
                            onRemoveDept={removeCoopDept}
                            testIdPrefix="sup-create-coop"
                        />
                    </Field>
                ) : null}

                {selectedBranches.length > 0 ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                            <span className="q-subtle">
                                如已明确具体执行人或支线完成标准，可展开预填（留空默认由各部门负责人/管理员指派）
                            </span>
                            <Button
                                size="sm"
                                variant="ghost"
                                onClick={() => setShowAdvancedPrefill((p) => !p)}
                                data-testid="sup-create-toggle-prefill"
                            >
                                <span
                                    style={{
                                        display: 'inline-flex',
                                        transition: 'transform var(--sup-dur-fast, 160ms) var(--sup-ease-spring, ease)',
                                        transform: showAdvancedPrefill ? 'rotate(180deg)' : 'none',
                                    }}
                                    aria-hidden="true"
                                >
                                    <Icon name="chevronDown" size={14} />
                                </span>
                                <span>{showAdvancedPrefill ? '收起支线预填' : '展开预填执行人/标准'}</span>
                            </Button>
                        </div>
                        <CollapseBox open={showAdvancedPrefill} testId="sup-create-prefill-collapse">
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: 2 }}>
                                {selectedBranches.map(({ did, tag }) => {
                                    const dName = deptsById[did]?.name || `#${did}`;
                                    const cfg = branchConfigs[did] || {};
                                    const isCoopBranch = tag === '配合';
                                    return (
                                        <div key={`${tag}-${did}`} className="sup-branch-card">
                                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                                <Tag>{tag}</Tag>
                                                <span style={{ fontWeight: 600 }}>{dName}</span>
                                            </div>
                                            <div className="sup-kv-grid">
                                                <Field label={isCoopBranch ? '配合人员（可选预填）' : '具体执行人（可选预填）'}>
                                                    <PersonPicker
                                                        users={personList}
                                                        preferDeptName={dName}
                                                        value={cfg.executor || ''}
                                                        onChange={(v) => updateBranchCfg(did, { executor: v })}
                                                        placeholder="留空由部门负责人/管理员指派"
                                                        testId={`sup-create-exec-${did}`}
                                                    />
                                                </Field>
                                                {!isCoopBranch ? (
                                                    <>
                                                        <Field label="支线完成时限（可选）">
                                                            <DatePickerCn
                                                                value={cfg.deadline || ''}
                                                                onChange={(v) => updateBranchCfg(did, { deadline: v })}
                                                                testId={`sup-create-dl-${did}`}
                                                            />
                                                        </Field>
                                                        <Field label="反馈频率">
                                                            <Combobox
                                                                value={cfg.freq || defaultFreq}
                                                                onChange={(v) => updateBranchCfg(did, { freq: v })}
                                                                options={FREQ_OPTIONS}
                                                            />
                                                        </Field>
                                                    </>
                                                ) : null}
                                            </div>
                                            {!isCoopBranch && catFields.standard !== false ? (
                                                <Field label="本支线完成标准（可选预填）">
                                                    <Textarea
                                                        rows={2}
                                                        value={cfg.standard || ''}
                                                        onChange={(e) => updateBranchCfg(did, { standard: e.target.value })}
                                                        placeholder="可选预填量化交付标准，或留空交由执行人确认完成标准…"
                                                    />
                                                </Field>
                                            ) : null}
                                            {!isCoopBranch ? (
                                                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                                                        <span className="q-subtle">阶段里程碑节点（可选预填）</span>
                                                        <Button
                                                            size="sm"
                                                            variant="ghost"
                                                            icon="plus"
                                                            onClick={() => {
                                                                const curMs = cfg.milestones || [];
                                                                updateBranchCfg(did, {
                                                                    milestones: [
                                                                        ...curMs,
                                                                        {
                                                                            id: `m${Date.now()}_${curMs.length + 1}`,
                                                                            title: '',
                                                                            due_date: cfg.deadline || deadline || '',
                                                                            done: false,
                                                                        },
                                                                    ],
                                                                });
                                                            }}
                                                            data-testid={`sup-create-ms-add-${did}`}
                                                        >
                                                            添加阶段节点
                                                        </Button>
                                                    </div>
                                                    {(cfg.milestones || []).length > 0 ? (
                                                        <div className="sup-milestone-list">
                                                            {(cfg.milestones || []).map((ms, mIdx) => (
                                                                <div
                                                                    key={ms.id || mIdx}
                                                                    className="sup-milestone-row"
                                                                    style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}
                                                                >
                                                                    <div style={{ flex: '1 1 200px', minWidth: 150 }}>
                                                                        <Input
                                                                            size="sm"
                                                                            value={ms.title || ''}
                                                                            onChange={(e) => {
                                                                                const nextMs = (cfg.milestones || []).map((item, i) =>
                                                                                    i === mIdx ? { ...item, title: e.target.value } : item,
                                                                                );
                                                                                updateBranchCfg(did, { milestones: nextMs });
                                                                            }}
                                                                            placeholder={`阶段节点 #${mIdx + 1} 交付目标…`}
                                                                        />
                                                                    </div>
                                                                    <div style={{ width: 164 }}>
                                                                        <DateInputCn
                                                                            size="sm"
                                                                            value={ms.due_date || ''}
                                                                            onChange={(v) => {
                                                                                const nextMs = (cfg.milestones || []).map((item, i) =>
                                                                                    i === mIdx ? { ...item, due_date: v || '' } : item,
                                                                                );
                                                                                updateBranchCfg(did, { milestones: nextMs });
                                                                            }}
                                                                            allowClear
                                                                            placeholder="节点时限"
                                                                        />
                                                                    </div>
                                                                    <IconButton
                                                                        size="sm"
                                                                        icon="trash"
                                                                        label="移除阶段节点"
                                                                        onClick={() => {
                                                                            const nextMs = (cfg.milestones || []).filter((_, i) => i !== mIdx);
                                                                            updateBranchCfg(did, { milestones: nextMs });
                                                                        }}
                                                                    />
                                                                </div>
                                                            ))}
                                                        </div>
                                                    ) : null}
                                                </div>
                                            ) : null}
                                        </div>
                                    );
                                })}
                            </div>
                        </CollapseBox>
                    </div>
                ) : null}

                <CustomFieldsGrid
                    customFields={customFields}
                    extra={extra}
                    personList={personList}
                    enabledDepts={enabledDepts}
                    onChange={(key, val) => {
                        setExtra((p) => ({ ...p, [key]: val }));
                        setDirty(true);
                    }}
                />
            </form>
        </Drawer>
    );
}
