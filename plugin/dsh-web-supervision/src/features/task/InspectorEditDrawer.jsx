// 督办专责免审批维护任务抽屉（纯中文日期、并排多领导并行会签配置、配合部门仅展示与防误删确认）
import React, { useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    Drawer,
    Field,
    PersonPicker,
    SuggestInput,
    Tag,
    Textarea,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { FREQ_OPTIONS } from '../../lib/status.js';
import { confirmDiscardDirty, displayCode } from '../../lib/helpers.js';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';
import { CustomFieldsGrid } from './CustomFieldsGrid.jsx';

function BranchSpecCard({ kind, spec, deptName, catFields, personList, onUpdate, onRemove }) {
    return (
        <div className="sup-branch-card">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Tag>主办</Tag>
                    <span style={{ fontWeight: 600 }}>{deptName}</span>
                </div>
                {onRemove ? (
                    <Button size="sm" variant="danger" icon="trash" onClick={onRemove}>
                        移除部门
                    </Button>
                ) : null}
            </div>
            <div className="sup-kv-grid">
                <Field label="具体执行人">
                    <PersonPicker
                        users={personList}
                        preferDeptName={deptName}
                        value={spec.executor}
                        onChange={(v) => onUpdate(kind, spec.dept_id, { executor: v })}
                    />
                </Field>
                {catFields.dept_head !== false ? (
                    <Field label="部门负责人（可多选 · 或签）">
                        <SerialLeaderPicker
                            users={personList}
                            preferDeptName={deptName}
                            value={spec.dept_heads || (spec.dept_head ? [spec.dept_head] : [])}
                            onChange={(v) =>
                                onUpdate(kind, spec.dept_id, {
                                    dept_heads: v,
                                    dept_head: v[0] || '',
                                })
                            }
                            placeholder="可多选多位部门负责人…"
                            testId={`sup-edit-dept-heads-${spec.dept_id}`}
                        />
                    </Field>
                ) : null}
                {catFields.lead_leader !== false ? (
                    <Field label="牵头领导（可选）">
                        <SerialLeaderPicker
                            users={personList}
                            value={spec.lead_leaders}
                            onChange={(v) => onUpdate(kind, spec.dept_id, { lead_leaders: v })}
                            placeholder="选择牵头领导（可留空）…"
                        />
                    </Field>
                ) : null}
                <Field label="支线时限">
                    <DatePickerCn
                        value={spec.deadline}
                        onChange={(v) => onUpdate(kind, spec.dept_id, { deadline: v })}
                    />
                </Field>
                <Field label="反馈频率">
                    <Combobox
                        value={spec.freq}
                        onChange={(v) => onUpdate(kind, spec.dept_id, { freq: v })}
                        options={FREQ_OPTIONS}
                    />
                </Field>
            </div>
            {catFields.standard !== false ? (
                <Field label="完成标准" hint="含阶段时间点的子标准将由系统在后台自动同步至工作日历">
                    <Textarea
                        rows={2}
                        value={spec.standard || ''}
                        onChange={(e) => onUpdate(kind, spec.dept_id, { standard: e.target.value })}
                        placeholder="本部门量化完成标准…"
                    />
                </Field>
            ) : null}
        </div>
    );
}

function mapLineSpec(ln, fallbackRoles = {}, { preserveExplicitEmpty = false } = {}) {
    const hasExplicitLls = Array.isArray(ln.lead_leaders);
    let lls = [];
    if (hasExplicitLls && (ln.lead_leaders.length > 0 || preserveExplicitEmpty)) {
        lls = [...ln.lead_leaders];
    } else if (!preserveExplicitEmpty && fallbackRoles.leader) {
        lls = [fallbackRoles.leader];
    }
    const rawHeads = Array.isArray(ln.dept_heads) && ln.dept_heads.length > 0
        ? ln.dept_heads.filter(Boolean)
        : ln.dept_head
          ? [ln.dept_head]
          : !preserveExplicitEmpty
            ? (Array.isArray(fallbackRoles.heads) && fallbackRoles.heads.length > 0
                  ? fallbackRoles.heads.filter(Boolean)
                  : fallbackRoles.head
                    ? [fallbackRoles.head]
                    : [])
            : [];
    return {
        dept_id: ln.dept_id,
        dept_admin: ln.dept_admin || fallbackRoles.admin || '',
        supervisor_head: ln.supervisor_head || '',
        dept_head: rawHeads[0] || '',
        dept_heads: rawHeads,
        lead_leaders: lls,
        executor: ln.executor || '',
        standard: ln.standard || '',
        deadline: ln.deadline || '',
        freq: ln.freq || 'weekly',
    };
}

export function InspectorEditDrawer({ open, detail, cats, depts, dictItems, personList, onClose, onSaved }) {
    const toast = useToast();
    const confirm = useConfirm();
    const [dirty, setDirty] = useState(false);
    const [busy, setBusy] = useState(false);

    const [categoryId, setCategoryId] = useState(String(detail.category_id));
    const [title, setTitle] = useState(detail.title || '');
    const [l1, setL1] = useState(detail.l1_name || '');
    const [l2, setL2] = useState(detail.l2_name || '');
    const [l3, setL3] = useState(detail.l3_name || '');
    const [assignDate, setAssignDate] = useState(detail.assign_date || '');
    const [deadline, setDeadline] = useState(detail.deadline || '');
    const [issueLeaders, setIssueLeaders] = useState(detail.issue_leaders || []);
    const [extra, setExtra] = useState({ ...(detail.extra || {}) });

    const existingDeptIds = useMemo(
        () => new Set((detail.lines || []).map((l) => Number(l.dept_id))),
        [detail.lines],
    );

    const deptsById = useMemo(() => {
        const m = {};
        for (const d of depts || []) m[d.id] = d;
        return m;
    }, [depts]);

    const [respSpecs, setRespSpecs] = useState(() =>
        (detail.resp_lines || []).map((ln) => mapLineSpec(ln, deptsById[ln.dept_id]?.roles, { preserveExplicitEmpty: true })),
    );
    const [coopSpecs, setCoopSpecs] = useState(() =>
        (detail.coop_lines || []).map((ln) => mapLineSpec(ln, deptsById[ln.dept_id]?.roles, { preserveExplicitEmpty: true })),
    );

    const activeCat = useMemo(
        () => (cats || []).find((c) => String(c.id) === String(categoryId)) || detail.category || {},
        [cats, categoryId, detail.category],
    );
    const catFields = activeCat.config?.fields || {};
    const customFields = activeCat.config?.custom_fields || [];

    const l1Options = useMemo(() => {
        const set = new Set((dictItems || []).map((d) => d.l1_name).filter(Boolean));
        if (l1) set.add(l1);
        return [...set].map((v) => ({ value: v, label: v }));
    }, [dictItems, l1]);

    const l2Options = useMemo(() => {
        const rows = l1 ? (dictItems || []).filter((d) => d.l1_name === l1) : dictItems || [];
        const set = new Set(rows.map((d) => d.l2_name).filter(Boolean));
        if (l2) set.add(l2);
        return [...set].map((v) => ({ value: v, label: v }));
    }, [dictItems, l1, l2]);

    const l3Options = useMemo(() => {
        let rows = l1 ? (dictItems || []).filter((d) => d.l1_name === l1) : dictItems || [];
        if (l2) rows = rows.filter((d) => d.l2_name === l2);
        const set = new Set(rows.map((d) => d.l3_name).filter(Boolean));
        if (l3) set.add(l3);
        return [...set].map((v) => ({ value: v, label: v }));
    }, [dictItems, l1, l2, l3]);

    const maxRespBranchDeadline = useMemo(() => {
        const valid = respSpecs.map((s) => s.deadline).filter((d) => /^\d{4}-\d{2}-\d{2}$/.test(d || ''));
        if (!valid.length) return '';
        return valid.sort().slice(-1)[0];
    }, [respSpecs]);

    const updateBranch = (kind, deptId, patch) => {
        setDirty(true);
        const setter = kind === 'resp' ? setRespSpecs : setCoopSpecs;
        setter((prev) => prev.map((s) => (s.dept_id === deptId ? { ...s, ...patch } : s)));
    };

    const confirmRemoveBranch = async (spec, deptName) => {
        const hasData =
            existingDeptIds.has(Number(spec.dept_id)) ||
            Boolean(spec.executor || spec.standard || spec.deadline);
        if (!hasData || !confirm) return true;
        return confirm({
            title: `确认移除「${deptName}」承办支线？`,
            body: '移除已有部门支线后，保存时将一并清理该部门已配置的节点人员与完成标准数据。',
            confirmText: '确认移除',
            cancelText: '保留支线',
            tone: 'danger',
        });
    };

    const toggleDept = async (kind, deptObj) => {
        if (kind === 'resp') {
            const found = respSpecs.find((s) => s.dept_id === deptObj.id);
            if (found) {
                const ok = await confirmRemoveBranch(found, deptObj.name);
                if (!ok) return;
                setDirty(true);
                setRespSpecs((prev) => prev.filter((s) => s.dept_id !== deptObj.id));
            } else {
                setDirty(true);
                setCoopSpecs((prev) => prev.filter((s) => s.dept_id !== deptObj.id));
                setRespSpecs((prev) => [
                    ...prev,
                    mapLineSpec(
                        { dept_id: deptObj.id, deadline, freq: activeCat.config?.default_freq || 'weekly' },
                        deptObj.roles,
                    ),
                ]);
            }
        } else {
            if (respSpecs.some((s) => s.dept_id === deptObj.id)) return;
            const found = coopSpecs.find((s) => s.dept_id === deptObj.id);
            if (found) {
                const ok = await confirmRemoveBranch(found, deptObj.name);
                if (!ok) return;
                setDirty(true);
                setCoopSpecs((prev) => prev.filter((s) => s.dept_id !== deptObj.id));
            } else {
                setDirty(true);
                setCoopSpecs((prev) => [
                    ...prev,
                    mapLineSpec(
                        { dept_id: deptObj.id, deadline, freq: activeCat.config?.default_freq || 'weekly' },
                        deptObj.roles,
                    ),
                ]);
            }
        }
    };

    const handleSave = async () => {
        if (!title.trim()) {
            toast?.('任务内容不能为空', 'danger');
            return;
        }
        if (catFields.issue_leader !== false && (!issueLeaders || issueLeaders.length === 0)) {
            toast?.('请选择任务下达领导', 'danger');
            return;
        }
        if (respSpecs.length === 0) {
            toast?.('请至少保留一个主办部门', 'danger');
            return;
        }
        for (const cf of customFields) {
            if (cf.required && !String(extra[cf.key] ?? '').trim()) {
                toast?.(`请填写必填项「${cf.label}」`, 'danger');
                return;
            }
        }
        setBusy(true);
        try {
            await supApi(`/tasks/${detail.id}`, {
                method: 'PATCH',
                body: {
                    category_id: Number(categoryId),
                    title: title.trim(),
                    l1_name: l1.trim(),
                    l2_name: l2.trim(),
                    l3_name: l3.trim(),
                    assign_date: assignDate,
                    deadline,
                    issue_leaders: issueLeaders,
                    included: true,
                    extra,
                    resp_depts: respSpecs,
                    coop_depts: coopSpecs.map((s) => ({ dept_id: s.dept_id })),
                },
            });
            setDirty(false);
            toast?.('任务信息与节点人员已更新');
            await onSaved();
        } catch (err) {
            toast?.(err.message || '保存失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const enabledDepts = (depts || []).filter((d) => d.enabled !== false);

    const handleRequestClose = () => confirmDiscardDirty(dirty, confirm, onClose);

    return (
        <Drawer
            open={open}
            size="l"
            eyebrow={`事项编号 ${displayCode(detail)}（终身唯一锁定）`}
            title="维护任务与节点人员"
            dirty={dirty}
            onClose={() => {
                if (!busy) onClose?.();
            }}
            testId="sup-inspector-edit-drawer"
            footer={
                <>
                    <Button variant="ghost" onClick={handleRequestClose}>取消</Button>
                    <Button variant="primary" busy={busy} onClick={handleSave} data-testid="sup-edit-save">
                        保存修改
                    </Button>
                </>
            }
        >
            <div style={{ display: 'flex', flexDirection: 'column', gap: 18 }}>
                <div className="sup-kv-grid">
                    <Field label="任务类别" required>
                        <Combobox
                            value={categoryId}
                            onChange={(v) => {
                                setCategoryId(v);
                                setDirty(true);
                            }}
                            options={(cats || [])
                                .filter((c) => c.enabled !== false)
                                .map((c) => ({ value: String(c.id), label: c.name }))}
                        />
                    </Field>
                    {catFields.assign_date !== false ? (
                        <Field label="任务下达时间">
                            <DatePickerCn
                                value={assignDate}
                                onChange={(v) => {
                                    setAssignDate(v);
                                    setDirty(true);
                                }}
                            />
                        </Field>
                    ) : null}
                    <Field
                        label="整单完成时限"
                        hint="可直接设定整单完成时限，或取主办支线最晚时限"
                        style={{ gridColumn: '1 / -1' }}
                    >
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                            <div style={{ width: 220, maxWidth: '100%' }}>
                                <DatePickerCn
                                    value={deadline}
                                    onChange={(v) => {
                                        setDeadline(v);
                                        setDirty(true);
                                    }}
                                    testId="sup-edit-deadline"
                                />
                            </div>
                            {maxRespBranchDeadline ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
                                    style={{ height: 34 }}
                                    onClick={() => {
                                        setDeadline(maxRespBranchDeadline);
                                        setDirty(true);
                                    }}
                                    data-testid="sup-edit-sync-max-deadline"
                                >
                                    取主办最晚时限
                                </Button>
                            ) : null}
                        </div>
                    </Field>
                </div>

                <Field label="任务内容" required>
                    <Textarea
                        rows={3}
                        value={title}
                        onChange={(e) => {
                            setTitle(e.target.value);
                            setDirty(true);
                        }}
                        data-testid="sup-edit-title"
                    />
                </Field>

                {catFields.l1_l2_l3 !== false ? (
                    <div className="sup-kv-grid">
                        <Field label="Ⅰ级分类">
                            <SuggestInput
                                options={l1Options}
                                value={l1}
                                onChange={(val) => {
                                    setL1(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅰ级分类"
                                testId="sup-edit-l1"
                            />
                        </Field>
                        <Field label="Ⅱ级分类">
                            <SuggestInput
                                options={l2Options}
                                value={l2}
                                onChange={(val) => {
                                    setL2(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅱ级分类"
                                testId="sup-edit-l2"
                            />
                        </Field>
                        <Field label="Ⅲ级分类">
                            <SuggestInput
                                options={l3Options}
                                value={l3}
                                onChange={(val) => {
                                    setL3(val);
                                    setDirty(true);
                                }}
                                placeholder="选择或输入Ⅲ级分类"
                                testId="sup-edit-l3"
                            />
                        </Field>
                    </div>
                ) : null}

                {catFields.issue_leader !== false ? (
                    <Field label="任务下达领导" required>
                        <SerialLeaderPicker
                            users={personList}
                            value={issueLeaders}
                            onChange={(v) => {
                                setIssueLeaders(v);
                                setDirty(true);
                            }}
                            placeholder="选择任务下达领导"
                        />
                    </Field>
                ) : null}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <div className="q-section-title">主办部门列表与可选牵头领导配置</div>
                    <Combobox
                        searchable
                        value=""
                        onChange={(val) => {
                            if (!val) return;
                            const dObj = deptsById[Number(val)];
                            if (dObj) toggleDept('resp', dObj);
                        }}
                        options={enabledDepts
                            .filter((d) => !respSpecs.some((s) => s.dept_id === d.id))
                            .map((d) => ({ value: String(d.id), label: d.name }))}
                        placeholder="点击下拉添加主办部门…"
                    />
                    {respSpecs.map((sp) => (
                        <BranchSpecCard
                            key={sp.dept_id}
                            kind="resp"
                            spec={sp}
                            deptName={deptsById[sp.dept_id]?.name || `#${sp.dept_id}`}
                            catFields={catFields}
                            personList={personList}
                            onUpdate={updateBranch}
                            onRemove={() => {
                                const dObj = deptsById[sp.dept_id] || { id: sp.dept_id, name: `#${sp.dept_id}` };
                                toggleDept('resp', dObj);
                            }}
                        />
                    ))}
                </div>

                {catFields.coop_depts !== false ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div className="q-section-title">会办 / 配合部门（仅展示，不触发线上流转）</div>
                        <Combobox
                            searchable
                            value=""
                            onChange={(val) => {
                                if (!val) return;
                                const dObj = deptsById[Number(val)];
                                if (dObj) toggleDept('coop', dObj);
                            }}
                            options={enabledDepts
                                .filter(
                                    (d) =>
                                        !respSpecs.some((s) => s.dept_id === d.id) &&
                                        !coopSpecs.some((s) => s.dept_id === d.id),
                                )
                                .map((d) => ({ value: String(d.id), label: d.name }))}
                            placeholder="可选添加配合部门…"
                        />
                        {coopSpecs.length > 0 ? (
                            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                                {coopSpecs.map((sp) => (
                                    <Tag
                                        key={sp.dept_id}
                                        onRemove={() => {
                                            setDirty(true);
                                            setCoopSpecs((prev) => prev.filter((x) => x.dept_id !== sp.dept_id));
                                        }}
                                    >
                                        {deptsById[sp.dept_id]?.name || `#${sp.dept_id}`}
                                    </Tag>
                                ))}
                            </div>
                        ) : null}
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
            </div>
        </Drawer>
    );
}
