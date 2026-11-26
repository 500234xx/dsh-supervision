import React from 'react';
import { Combobox, Field, IconButton, Input, InlineNotice, Switch, Tag, Textarea } from '@dsh-web/ui';

export function CandidateList({ candidates = [], onChange, depts = [] }) {
    const deptOptions = depts
        .filter((d) => d.enabled !== false)
        .map((d) => ({ value: d.id, label: d.name }));

    const updateAt = (idx, patch) => {
        const next = candidates.map((c, i) => (i === idx ? { ...c, ...patch } : c));
        onChange(next);
    };

    const removeAt = (idx) => {
        onChange(candidates.filter((_, i) => i !== idx));
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="sup-import-candidates">
            {candidates.map((cand, idx) => {
                const badDepts = [
                    ...(cand.unresolved_resp_depts || []),
                    ...(cand.unresolved_coop_depts || []),
                ];
                return (
                    <div key={idx} className="sup-branch-card">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <span style={{ fontWeight: 600 }}>事项 #{idx + 1}</span>
                                {cand.code ? (
                                    <Tag>{`命中已有编号 ${cand.code}（原地更新）`}</Tag>
                                ) : (
                                    <Tag>新建事项</Tag>
                                )}
                            </div>
                            <IconButton
                                icon="trash"
                                label="移除该候选条"
                                size="sm"
                                onClick={() => removeAt(idx)}
                            />
                        </div>

                        {badDepts.length > 0 ? (
                            <InlineNotice tone="warn" title={`存在未自动匹配的部门简称：${badDepts.join('、')}`}>
                                请在下方主办或配合部门下拉框中手工确认对应部门。
                            </InlineNotice>
                        ) : null}

                        <Field label="任务内容" required>
                            <Textarea
                                rows={2}
                                value={cand.title || ''}
                                onChange={(e) => updateAt(idx, { title: e.target.value })}
                            />
                        </Field>

                        <div className="sup-kv-grid">
                            <Field label="Ⅰ级分类">
                                <Input
                                    value={cand.l1_name || ''}
                                    onChange={(e) => updateAt(idx, { l1_name: e.target.value })}
                                />
                            </Field>
                            <Field label="Ⅱ级分类">
                                <Input
                                    value={cand.l2_name || ''}
                                    onChange={(e) => updateAt(idx, { l2_name: e.target.value })}
                                />
                            </Field>
                            <Field label="Ⅲ级分类">
                                <Input
                                    value={cand.l3_name || ''}
                                    onChange={(e) => updateAt(idx, { l3_name: e.target.value })}
                                />
                            </Field>
                        </div>

                        <div className="sup-kv-grid">
                            <Field label="主办部门" required>
                                <Combobox
                                    multiple
                                    searchable
                                    value={cand.resp_dept_ids || []}
                                    onChange={(vals) =>
                                        updateAt(idx, {
                                            resp_dept_ids: vals.map(Number),
                                            dept_names: undefined,
                                        })
                                    }
                                    options={deptOptions}
                                    placeholder="选择主办部门"
                                />
                            </Field>
                            <Field label="配合部门">
                                <Combobox
                                    multiple
                                    searchable
                                    value={cand.coop_dept_ids || []}
                                    onChange={(vals) =>
                                        updateAt(idx, {
                                            coop_dept_ids: vals.map(Number),
                                            assist_names: undefined,
                                        })
                                    }
                                    options={deptOptions}
                                    placeholder="可选配合部门"
                                />
                            </Field>
                        </div>

                        <div className="sup-kv-grid">
                            <Field label="交办时间">
                                <Input
                                    type="date"
                                    value={cand.assign_date || ''}
                                    onChange={(e) => updateAt(idx, { assign_date: e.target.value })}
                                />
                            </Field>
                            <Field label="完成时限">
                                <Input
                                    type="date"
                                    value={cand.deadline || ''}
                                    onChange={(e) => updateAt(idx, { deadline: e.target.value })}
                                />
                            </Field>
                            <Field label="纳入督办统计">
                                <div style={{ paddingTop: 6 }}>
                                    <Switch
                                        checked={cand.included !== false}
                                        onChange={(v) => updateAt(idx, { included: v })}
                                        label="纳入督办统计"
                                    />
                                </div>
                            </Field>
                        </div>
                    </div>
                );
            })}
        </div>
    );
}
