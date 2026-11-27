import React, { useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    Drawer,
    Field,
    Input,
    PersonPicker,
    Switch,
    Textarea,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';

export function CreateDrawer({ open, initialCategoryId, onClose, onSwitchImport }) {
    const { cats, depts, dictItems, personList, reload } = useSupData();
    const toast = useToast();

    const enabledCats = useMemo(() => (cats || []).filter((c) => c.enabled !== false), [cats]);
    const defaultCatId = initialCategoryId || enabledCats[0]?.id || '';

    const [dirty, setDirty] = useState(false);
    const [busy, setBusy] = useState(false);
    const [categoryId, setCategoryId] = useState(String(defaultCatId));
    const [title, setTitle] = useState('');
    const [l1, setL1] = useState('');
    const [l2, setL2] = useState('');
    const [l3, setL3] = useState('');
    const [assignDate, setAssignDate] = useState(todayIsoCn());
    const [deadline, setDeadline] = useState('');
    const [respIds, setRespIds] = useState([]);
    const [coopIds, setCoopIds] = useState([]);
    const [branchLeaders, setBranchLeaders] = useState({});
    const [issueLeaders, setIssueLeaders] = useState([]);
    const [included, setIncluded] = useState(true);
    const [remark, setRemark] = useState('');
    const [extra, setExtra] = useState({});

    const activeCat = useMemo(
        () => enabledCats.find((c) => String(c.id) === String(categoryId)) || enabledCats[0] || {},
        [enabledCats, categoryId],
    );
    const catFields = activeCat.config?.fields || {};
    const customFields = activeCat.config?.custom_fields || [];
    const enabledDepts = useMemo(() => (depts || []).filter((d) => d.enabled !== false), [depts]);
    const deptsById = useMemo(() => {
        const m = {};
        for (const d of enabledDepts) m[d.id] = d;
        return m;
    }, [enabledDepts]);

    const getDefaultLeaders = (did) => {
        const ldr = deptsById[did]?.roles?.leader;
        return ldr ? [ldr] : [];
    };

    const l1Suggestions = useMemo(
        () => [...new Set((dictItems || []).map((d) => d.l1_name).filter(Boolean))],
        [dictItems],
    );
    const l2Suggestions = useMemo(() => {
        const subset = l1 ? (dictItems || []).filter((d) => d.l1_name === l1) : dictItems || [];
        return [...new Set(subset.map((d) => d.l2_name).filter(Boolean))];
    }, [dictItems, l1]);

    const toggleResp = (did) => {
        setDirty(true);
        setRespIds((prev) => {
            if (prev.includes(did)) return prev.filter((x) => x !== did);
            setCoopIds((c) => c.filter((x) => x !== did));
            setBranchLeaders((bl) => (did in bl ? bl : { ...bl, [did]: getDefaultLeaders(did) }));
            return [...prev, did];
        });
    };

    const toggleCoop = (did) => {
        if (respIds.includes(did)) return;
        setDirty(true);
        setCoopIds((prev) => {
            if (prev.includes(did)) return prev.filter((x) => x !== did);
            setBranchLeaders((bl) => (did in bl ? bl : { ...bl, [did]: getDefaultLeaders(did) }));
            return [...prev, did];
        });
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
        const buildSpec = (did) => ({
            dept_id: did,
            ...(catFields.lead_leader !== false
                ? { lead_leaders: branchLeaders[did] ?? getDefaultLeaders(did) }
                : {}),
        });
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
                    resp_depts: respIds.map(buildSpec),
                    coop_depts: coopIds.map(buildSpec),
                    issue_leaders: issueLeaders,
                    included,
                    remark: remark.trim(),
                    extra,
                },
            });
            setDirty(false);
            toast?.(`已立项发布（编号 ${res.code}）`);
            await reload();
            onClose();
        } catch (err) {
            toast?.(err.message || '新建任务失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <Drawer
            open={open}
            size="m"
            title="新建督办任务"
            dirty={dirty}
            onClose={onClose}
            tools={
                onSwitchImport ? (
                    <Button
                        size="sm"
                        variant="ghost"
                        icon="upload"
                        onClick={() => onSwitchImport(Number(categoryId) || null)}
                    >
                        从纪要或台账导入
                    </Button>
                ) : null
            }
            footer={
                <>
                    <Button variant="ghost" onClick={onClose}>取消</Button>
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
                            <Input
                                type="date"
                                value={assignDate}
                                onChange={(e) => {
                                    setAssignDate(e.target.value);
                                    setDirty(true);
                                }}
                                data-testid="sup-create-assign-date"
                            />
                        </Field>
                    ) : null}
                    <Field label="完成时限（可选，或由承办部门拟定）">
                        <Input
                            type="date"
                            value={deadline}
                            onChange={(e) => {
                                setDeadline(e.target.value);
                                setDirty(true);
                            }}
                            data-testid="sup-create-deadline"
                        />
                    </Field>
                </div>

                {catFields.l1_l2_l3 !== false ? (
                    <div className="sup-kv-grid">
                        <Field label="Ⅰ级分类">
                            <Input
                                list="sup-create-l1-list"
                                value={l1}
                                onChange={(e) => {
                                    setL1(e.target.value);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅰ级分类"
                                data-testid="sup-create-l1"
                            />
                            <datalist id="sup-create-l1-list">
                                {l1Suggestions.map((s) => <option key={s} value={s} />)}
                            </datalist>
                        </Field>
                        <Field label="Ⅱ级分类">
                            <Input
                                list="sup-create-l2-list"
                                value={l2}
                                onChange={(e) => {
                                    setL2(e.target.value);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅱ级分类"
                                data-testid="sup-create-l2"
                            />
                            <datalist id="sup-create-l2-list">
                                {l2Suggestions.map((s) => <option key={s} value={s} />)}
                            </datalist>
                        </Field>
                        <Field label="Ⅲ级分类（可选）">
                            <Input
                                value={l3}
                                onChange={(e) => {
                                    setL3(e.target.value);
                                    setDirty(true);
                                }}
                                placeholder="专项标签或子项"
                                data-testid="sup-create-l3"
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

                <Field label="主办部门（至少选 1 个）" required>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        {enabledDepts.map((d) => {
                            const checked = respIds.includes(d.id);
                            return (
                                <label
                                    key={d.id}
                                    style={{
                                        display: 'inline-flex',
                                        alignItems: 'center',
                                        gap: 6,
                                        padding: '5px 10px',
                                        borderRadius: 'var(--q-r-md)',
                                        background: checked ? 'var(--q-brand-subtle)' : 'var(--q-surface-2)',
                                        color: checked ? 'var(--q-brand-text)' : 'var(--q-text-1)',
                                        fontSize: 'var(--q-fs-body-sm)',
                                        cursor: 'pointer',
                                    }}
                                >
                                    <input
                                        type="checkbox"
                                        checked={checked}
                                        onChange={() => toggleResp(d.id)}
                                        data-testid={`sup-resp-${d.id}`}
                                    />
                                    <span>{d.name}</span>
                                </label>
                            );
                        })}
                    </div>
                </Field>

                {catFields.coop_depts !== false ? (
                    <Field label="配合部门（可选，与主办同构承接反馈）">
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                            {enabledDepts
                                .filter((d) => !respIds.includes(d.id))
                                .map((d) => {
                                    const checked = coopIds.includes(d.id);
                                    return (
                                        <label
                                            key={d.id}
                                            style={{
                                                display: 'inline-flex',
                                                alignItems: 'center',
                                                gap: 6,
                                                padding: '5px 10px',
                                                borderRadius: 'var(--q-r-md)',
                                                background: checked ? 'var(--q-brand-subtle)' : 'var(--q-surface-2)',
                                                color: checked ? 'var(--q-brand-text)' : 'var(--q-text-2)',
                                                fontSize: 'var(--q-fs-body-sm)',
                                                cursor: 'pointer',
                                            }}
                                        >
                                            <input
                                                type="checkbox"
                                                checked={checked}
                                                onChange={() => toggleCoop(d.id)}
                                                data-testid={`sup-assist-${d.id}`}
                                            />
                                            <span>{d.name}</span>
                                        </label>
                                    );
                                })}
                        </div>
                    </Field>
                ) : null}

                {catFields.lead_leader !== false && (respIds.length > 0 || coopIds.length > 0) ? (
                    <Field label="各支线牵头领导（默认带出部门分管领导，可按支线改派或多人串行）">
                        <div className="sup-kv-grid">
                            {[
                                ...respIds.map((did) => ({ did, tag: '主办' })),
                                ...coopIds.map((did) => ({ did, tag: '配合' })),
                            ].map(({ did, tag }) => {
                                const dName = deptsById[did]?.name || `#${did}`;
                                return (
                                    <Field key={`${tag}-${did}`} label={`${tag} · ${dName}`}>
                                        <PersonPicker
                                            multiple
                                            users={personList}
                                            value={branchLeaders[did] ?? getDefaultLeaders(did)}
                                            onChange={(v) => {
                                                setBranchLeaders((prev) => ({ ...prev, [did]: v }));
                                                setDirty(true);
                                            }}
                                            placeholder="选择本支线牵头领导"
                                            testId={`sup-create-lead-${did}`}
                                        />
                                    </Field>
                                );
                            })}
                        </div>
                    </Field>
                ) : null}

                {catFields.issue_leader !== false ? (
                    <Field label="任务下达领导（可选，多人按选择顺序串行终审）">
                        <PersonPicker
                            multiple
                            users={personList}
                            value={issueLeaders}
                            onChange={(v) => {
                                setIssueLeaders(v);
                                setDirty(true);
                            }}
                            placeholder="选择任务下达领导"
                            testId="sup-create-issue-leaders"
                        />
                    </Field>
                ) : null}

                {customFields.length > 0 ? (
                    <div className="sup-kv-grid">
                        {customFields.map((cf) => (
                            <Field key={cf.key} label={cf.label} required={cf.required}>
                                {cf.type === 'select' ? (
                                    <Combobox
                                        allowClear={!cf.required}
                                        value={extra[cf.key] || ''}
                                        onChange={(v) => {
                                            setExtra((p) => ({ ...p, [cf.key]: v }));
                                            setDirty(true);
                                        }}
                                        options={(cf.options || []).map((o) => ({ value: o, label: o }))}
                                    />
                                ) : cf.type === 'user' ? (
                                    <PersonPicker
                                        users={personList}
                                        value={extra[cf.key] || ''}
                                        onChange={(v) => {
                                            setExtra((p) => ({ ...p, [cf.key]: v }));
                                            setDirty(true);
                                        }}
                                    />
                                ) : cf.type === 'dept' ? (
                                    <Combobox
                                        allowClear={!cf.required}
                                        searchable
                                        value={extra[cf.key] != null ? String(extra[cf.key]) : ''}
                                        onChange={(v) => {
                                            setExtra((p) => ({ ...p, [cf.key]: v }));
                                            setDirty(true);
                                        }}
                                        options={enabledDepts.map((d) => ({ value: String(d.id), label: d.name }))}
                                    />
                                ) : (
                                    <Input
                                        type={cf.type === 'date' ? 'date' : cf.type === 'number' ? 'number' : 'text'}
                                        value={extra[cf.key] || ''}
                                        onChange={(e) => {
                                            setExtra((p) => ({ ...p, [cf.key]: e.target.value }));
                                            setDirty(true);
                                        }}
                                    />
                                )}
                            </Field>
                        ))}
                    </div>
                ) : null}

                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                    <Switch
                        checked={included}
                        onChange={(v) => {
                            setIncluded(v);
                            setDirty(true);
                        }}
                        label="纳入驾驶舱统计"
                        testId="sup-create-included"
                    />
                    <span style={{ fontSize: 'var(--q-fs-body-sm)' }}>纳入驾驶舱统计（未纳入的一般事项仍正常归集至周月报）</span>
                </label>

                {catFields.remark !== false ? (
                    <Field label="备注（可选）">
                        <Textarea
                            rows={2}
                            value={remark}
                            onChange={(e) => {
                                setRemark(e.target.value);
                                setDirty(true);
                            }}
                            placeholder="补充说明或来源文件文号…"
                        />
                    </Field>
                ) : null}
            </form>
        </Drawer>
    );
}
