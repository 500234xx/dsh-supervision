// 督办专责免审批维护任务抽屉（纯中文日期、串行领导 ①→② 顺位调整、移除已有支线防误删确认提示）
import React, { useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    Drawer,
    Field,
    Input,
    PersonPicker,
    Switch,
    Tag,
    Textarea,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { FREQ_OPTIONS } from '../../lib/status.js';
import { displayCode } from '../../lib/helpers.js';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import { SerialLeaderPicker } from '../../shared/SerialLeaderPicker.jsx';
import { CustomFieldsGrid } from './CustomFieldsGrid.jsx';

function BranchSpecCard({ kind, spec, deptName, catFields, personList, onUpdate }) {
    const isResp = kind === 'resp';
    return (
        <div className="sup-branch-card">
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Tag>{isResp ? '主办' : '配合'}</Tag>
                <span style={{ fontWeight: 600 }}>{deptName}</span>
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
                {catFields.supervisor_head !== false ? (
                    <Field label="任务监管主任">
                        <PersonPicker
                            users={personList}
                            preferDeptName={deptName}
                            value={spec.supervisor_head}
                            onChange={(v) => onUpdate(kind, spec.dept_id, { supervisor_head: v })}
                        />
                    </Field>
                ) : null}
                {catFields.dept_head !== false ? (
                    <Field label="部门负责人">
                        <PersonPicker
                            users={personList}
                            preferDeptName={deptName}
                            value={spec.dept_head}
                            onChange={(v) => onUpdate(kind, spec.dept_id, { dept_head: v })}
                        />
                    </Field>
                ) : null}
                {catFields.lead_leader !== false ? (
                    <Field label="牵头领导（支持多人 ①→② 串行）">
                        <SerialLeaderPicker
                            users={personList}
                            value={spec.lead_leaders}
                            onChange={(v) => onUpdate(kind, spec.dept_id, { lead_leaders: v })}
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
                <Field label="完成标准">
                    <Textarea
                        rows={2}
                        value={spec.standard || ''}
                        onChange={(e) => onUpdate(kind, spec.dept_id, { standard: e.target.value })}
                        placeholder={isResp ? '本部门量化完成标准…' : '本配合部门量化完成标准…'}
                    />
                </Field>
            ) : null}
        </div>
    );
}

function mapLineSpec(ln, fallbackRoles = {}) {
    return {
        dept_id: ln.dept_id,
        dept_admin: ln.dept_admin || fallbackRoles.admin || '',
        supervisor_head: ln.supervisor_head || '',
        dept_head: ln.dept_head || fallbackRoles.head || '',
        lead_leaders: ln.lead_leaders?.length ? [...ln.lead_leaders] : (fallbackRoles.leader ? [fallbackRoles.leader] : []),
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
    const [included, setIncluded] = useState(Boolean(detail.included));
    const [remark, setRemark] = useState(detail.remark || '');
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
        (detail.resp_lines || []).map((ln) => mapLineSpec(ln, deptsById[ln.dept_id]?.roles)),
    );
    const [coopSpecs, setCoopSpecs] = useState(() =>
        (detail.coop_lines || []).map((ln) => mapLineSpec(ln, deptsById[ln.dept_id]?.roles)),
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
            body: '移除已有部门支线后，保存时将一并清理该部门已配置的节点人员与承接方案数据。',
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
                    included,
                    remark: remark.trim(),
                    extra,
                    resp_depts: respSpecs,
                    coop_depts: coopSpecs,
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

    return (
        <Drawer
            open={open}
            size="l"
            eyebrow={`事项编号 ${displayCode(detail)}（终身唯一锁定）`}
            title="维护任务与节点人员"
            dirty={dirty}
            onClose={onClose}
            testId="sup-inspector-edit-drawer"
            footer={
                <>
                    <Button variant="ghost" onClick={onClose}>取消</Button>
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
                        <Field label="交办时间">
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
                    >
                        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <DatePickerCn
                                value={deadline}
                                onChange={(v) => {
                                    setDeadline(v);
                                    setDirty(true);
                                }}
                                testId="sup-edit-deadline"
                            />
                            {maxRespBranchDeadline ? (
                                <Button
                                    size="sm"
                                    variant="secondary"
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
                            <Input
                                list="sup-edit-l1-datalist"
                                value={l1}
                                onChange={(e) => {
                                    setL1(e.target.value);
                                    setDirty(true);
                                }}
                            />
                            <datalist id="sup-edit-l1-datalist">
                                {l1Options.map((o) => <option key={o.value} value={o.value} />)}
                            </datalist>
                        </Field>
                        <Field label="Ⅱ级分类">
                            <Input
                                list="sup-edit-l2-datalist"
                                value={l2}
                                onChange={(e) => {
                                    setL2(e.target.value);
                                    setDirty(true);
                                }}
                            />
                            <datalist id="sup-edit-l2-datalist">
                                {l2Options.map((o) => <option key={o.value} value={o.value} />)}
                            </datalist>
                        </Field>
                        <Field label="Ⅲ级分类">
                            <Input
                                value={l3}
                                onChange={(e) => {
                                    setL3(e.target.value);
                                    setDirty(true);
                                }}
                            />
                        </Field>
                    </div>
                ) : null}

                {catFields.issue_leader !== false ? (
                    <Field label="任务下达领导（按 ①→② 顺位串行终审）">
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
                    <div className="q-section-title">主办部门选择与节点配置</div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                        {enabledDepts.map((d) => {
                            const checked = respSpecs.some((s) => s.dept_id === d.id);
                            return (
                                <Button
                                    key={d.id}
                                    size="sm"
                                    variant={checked ? 'primary' : 'secondary'}
                                    onClick={() => toggleDept('resp', d)}
                                >
                                    {d.name}
                                </Button>
                            );
                        })}
                    </div>
                    {respSpecs.map((sp) => (
                        <BranchSpecCard
                            key={sp.dept_id}
                            kind="resp"
                            spec={sp}
                            deptName={deptsById[sp.dept_id]?.name || `#${sp.dept_id}`}
                            catFields={catFields}
                            personList={personList}
                            onUpdate={updateBranch}
                        />
                    ))}
                </div>

                {catFields.coop_depts !== false ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                        <div className="q-section-title">配合部门选择与节点配置</div>
                        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                            {enabledDepts
                                .filter((d) => !respSpecs.some((s) => s.dept_id === d.id))
                                .map((d) => {
                                    const checked = coopSpecs.some((s) => s.dept_id === d.id);
                                    return (
                                        <Button
                                            key={d.id}
                                            size="sm"
                                            variant={checked ? 'primary' : 'secondary'}
                                            onClick={() => toggleDept('coop', d)}
                                        >
                                            {d.name}
                                        </Button>
                                    );
                                })}
                        </div>
                        {coopSpecs.map((sp) => (
                            <BranchSpecCard
                                key={sp.dept_id}
                                kind="coop"
                                spec={sp}
                                deptName={deptsById[sp.dept_id]?.name || `#${sp.dept_id}`}
                                catFields={catFields}
                                personList={personList}
                                onUpdate={updateBranch}
                            />
                        ))}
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

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
                    <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
                        <Switch
                            checked={included}
                            onChange={(v) => {
                                setIncluded(v);
                                setDirty(true);
                            }}
                            label="纳入驾驶舱督办统计"
                        />
                        <span>纳入驾驶舱督办统计</span>
                    </label>
                </div>

                {catFields.remark !== false ? (
                    <Field label="备注">
                        <Textarea
                            rows={2}
                            value={remark}
                            onChange={(e) => {
                                setRemark(e.target.value);
                                setDirty(true);
                            }}
                        />
                    </Field>
                ) : null}
            </div>
        </Drawer>
    );
}
