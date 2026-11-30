import React, { useMemo } from 'react';
import { Combobox, Field, IconButton, Input, InlineNotice, Switch, Tag, Textarea } from '@dsh-web/ui';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';
import { displayCode } from '../../lib/helpers.js';

export function CandidateList({ candidates = [], onChange, depts = [], dictItems = [] }) {
    const deptOptions = depts
        .filter((d) => d.enabled !== false)
        .map((d) => ({ value: d.id, label: d.name }));

    const l1Suggestions = useMemo(
        () => [...new Set((dictItems || []).map((d) => d.l1_name).filter(Boolean))],
        [dictItems],
    );

    const updateAt = (idx, patch) => {
        const next = candidates.map((c, i) => (i === idx ? { ...c, ...patch } : c));
        onChange(next);
    };

    const removeAt = (idx) => {
        onChange(candidates.filter((_, i) => i !== idx));
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }} data-testid="sup-import-candidates">
            <datalist id="sup-cand-l1-list">
                {l1Suggestions.map((s) => (
                    <option key={s} value={s} />
                ))}
            </datalist>

            {candidates.map((cand, idx) => {
                const badResp = (cand.unresolved_resp_depts || []).filter(Boolean);
                const badCoop = (cand.unresolved_coop_depts || []).filter(Boolean);
                const badDepts = [...badResp, ...badCoop.filter((u) => !badResp.includes(u))];
                const l2Subset = cand.l1_name
                    ? (dictItems || []).filter((d) => d.l1_name === cand.l1_name)
                    : dictItems || [];
                const l2Suggestions = [...new Set(l2Subset.map((d) => d.l2_name).filter(Boolean))];
                const l2ListId = `sup-cand-l2-list-${idx}`;
                const shownCode = displayCode(cand);

                return (
                    <div key={idx} className="sup-branch-card">
                        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <span style={{ fontWeight: 600 }}>事项 #{idx + 1}</span>
                                {cand.code ? (
                                    <Tag>{`命中已有编号 ${shownCode}（原地更新）`}</Tag>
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
                            <InlineNotice
                                tone="danger"
                                title={`存在未识别的外部或未知单位：${badDepts.join('、')}`}
                                testId={`sup-cand-unknown-notice-${idx}`}
                            >
                                请在下方主办或配合部门下拉框中改选本单位合法部门，或点击未知单位胶囊右侧关闭按钮移除后方可发布。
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
                                    list="sup-cand-l1-list"
                                    value={cand.l1_name || ''}
                                    onChange={(e) => updateAt(idx, { l1_name: e.target.value })}
                                />
                            </Field>
                            <Field label="Ⅱ级分类">
                                <Input
                                    list={l2ListId}
                                    value={cand.l2_name || ''}
                                    onChange={(e) => updateAt(idx, { l2_name: e.target.value })}
                                />
                                <datalist id={l2ListId}>
                                    {l2Suggestions.map((s) => (
                                        <option key={s} value={s} />
                                    ))}
                                </datalist>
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
                                    onChange={(vals) => {
                                        const nextResp = vals.map(Number);
                                        const nextRespSet = new Set(nextResp);
                                        updateAt(idx, {
                                            resp_dept_ids: nextResp,
                                            coop_dept_ids: (cand.coop_dept_ids || []).filter(
                                                (id) => !nextRespSet.has(Number(id)),
                                            ),
                                            dept_names: undefined,
                                            unresolved_resp_depts: [],
                                        });
                                    }}
                                    options={deptOptions}
                                    placeholder="选择主办部门"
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
                            <Field label="配合部门">
                                <Combobox
                                    multiple
                                    searchable
                                    value={cand.coop_dept_ids || []}
                                    onChange={(vals) =>
                                        updateAt(idx, {
                                            coop_dept_ids: vals
                                                .map(Number)
                                                .filter((id) => !(cand.resp_dept_ids || []).includes(id)),
                                            assist_names: undefined,
                                            unresolved_coop_depts: [],
                                        })
                                    }
                                    options={deptOptions.filter(
                                        (o) => !(cand.resp_dept_ids || []).includes(Number(o.value)),
                                    )}
                                    placeholder="可选配合部门"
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
                                                {`未知协办：${u}`}
                                            </Tag>
                                        ))}
                                    </div>
                                ) : null}
                            </Field>
                        </div>

                        <div className="sup-kv-grid">
                            <Field label="交办时间">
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

                        <Field label="备注（可选）">
                            <Input
                                value={cand.remark || ''}
                                onChange={(e) => updateAt(idx, { remark: e.target.value })}
                                placeholder="补充说明或来源备注…"
                            />
                        </Field>
                    </div>
                );
            })}
        </div>
    );
}
