// 承办部门独立行列表与分管（牵头）领导 1 对 1 绑定选择器（杜绝多选部门在下拉框内堆叠截断与分管领导串审）
import React, { useMemo } from 'react';
import { Combobox, IconButton, Tag } from '@dsh-web/ui';
import { SerialLeaderPicker } from './SerialLeaderPicker.jsx';

export function DeptLeaderListPicker({
    kindLabel = '主办',
    selectedIds = [],
    excludeIds = [],
    excludeUsers = [],
    depts = [],
    personList = [],
    branchLeaders = {},
    showLeader = true,
    placeholder = '点击添加承办部门…',
    onAddDept,
    onRemoveDept,
    onChangeLeaders,
    testIdPrefix = 'sup-dept-list',
}) {
    const enabledDepts = useMemo(
        () => (depts || []).filter((d) => d.enabled !== false),
        [depts],
    );

    const deptsById = useMemo(() => {
        const m = {};
        for (const d of depts || []) m[Number(d.id)] = d;
        return m;
    }, [depts]);

    const selectedSet = useMemo(() => new Set((selectedIds || []).map(Number)), [selectedIds]);
    const excludeSet = useMemo(() => new Set((excludeIds || []).map(Number)), [excludeIds]);
    const excludeUserSet = useMemo(
        () => new Set((excludeUsers || []).map((u) => String(u || '').trim()).filter(Boolean)),
        [excludeUsers],
    );

    const addOptions = useMemo(
        () =>
            enabledDepts
                .filter((d) => !selectedSet.has(Number(d.id)) && !excludeSet.has(Number(d.id)))
                .map((d) => ({ value: String(d.id), label: d.name })),
        [enabledDepts, selectedSet, excludeSet],
    );

    const pickerUsers = useMemo(
        () =>
            excludeUserSet.size > 0
                ? (personList || []).filter((u) => !excludeUserSet.has(u.username))
                : personList || [],
        [personList, excludeUserSet],
    );

    const getDeptLeaders = (did) => {
        const key = String(did);
        if (Object.prototype.hasOwnProperty.call(branchLeaders || {}, key)) {
            return branchLeaders[key] || [];
        }
        if (Object.prototype.hasOwnProperty.call(branchLeaders || {}, Number(did))) {
            return branchLeaders[Number(did)] || [];
        }
        const defLdr = deptsById[Number(did)]?.roles?.leader;
        return defLdr && !excludeUserSet.has(defLdr) ? [defLdr] : [];
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }} data-testid={testIdPrefix}>
            <Combobox
                searchable
                value=""
                onChange={(val) => {
                    if (!val) return;
                    const did = Number(val);
                    if (Number.isFinite(did) && did > 0) {
                        onAddDept?.(did);
                    }
                }}
                options={addOptions}
                placeholder={addOptions.length > 0 ? placeholder : '全部可选部门已添加'}
                testId={`${testIdPrefix}-adder`}
            />

            {(selectedIds || []).length > 0 ? (
                <div className="sup-dept-leader-list">
                    {selectedIds.map((rawId, idx) => {
                        const did = Number(rawId);
                        const dept = deptsById[did];
                        const deptName = dept?.name || `#${did}`;
                        const leaders = getDeptLeaders(did);
                        return (
                            <div
                                key={did}
                                className="sup-dept-leader-row sup-stagger-item"
                                style={{ '--sup-i': idx }}
                                data-testid={`${testIdPrefix}-row-${did}`}
                            >
                                <div className="sup-dept-leader-row__dept">
                                    <Tag>{kindLabel}</Tag>
                                    <span style={{ fontWeight: 600 }}>{deptName}</span>
                                    {dept?.enabled === false ? <Tag tone="warn">已停用</Tag> : null}
                                </div>
                                {showLeader ? (
                                    <div className="sup-dept-leader-row__ldr">
                                        <span className="q-subtle sup-dept-leader-row__ldr-lbl">牵头领导（可选）：</span>
                                        <div style={{ flex: 1, minWidth: 160 }}>
                                            <SerialLeaderPicker
                                                users={pickerUsers}
                                                value={leaders}
                                                onChange={(nextLdrs) => onChangeLeaders?.(did, nextLdrs)}
                                                placeholder="选择牵头领导（可留空）…"
                                                testId={`${testIdPrefix}-ldr-${did}`}
                                            />
                                        </div>
                                    </div>
                                ) : null}
                                <div className="sup-dept-leader-row__rm">
                                    <IconButton
                                        icon="x"
                                        size="sm"
                                        label={`移除${deptName}`}
                                        onClick={() => onRemoveDept?.(did)}
                                        data-testid={`${testIdPrefix}-rm-${did}`}
                                    />
                                </div>
                            </div>
                        );
                    })}
                </div>
            ) : null}
        </div>
    );
}
