// 结构化可排序条目表：替代逗号/顿号/换行裸文本框的多条目配置组件
import React, { useRef } from 'react';
import { Button, IconButton, Input } from '@dsh-web/ui';

export function EditableListTable({
    items = [],
    onChange,
    prefixHeader = '序号',
    valueHeader = '内容',
    getPrefix = (idx) => String(idx + 1),
    placeholder = '请输入条目名称',
    addLabel = '添加条目',
    minItems = 1,
    maxItems = 0,
    testId,
}) {
    const list = Array.isArray(items) ? items : [];
    const keySeqRef = useRef(0);
    const rowKeysRef = useRef([]);
    while (rowKeysRef.current.length < list.length) {
        rowKeysRef.current.push(`elr-${++keySeqRef.current}`);
    }
    if (rowKeysRef.current.length > list.length) {
        rowKeysRef.current = rowKeysRef.current.slice(0, list.length);
    }

    const updateAt = (idx, val) => {
        const next = [...list];
        next[idx] = val;
        onChange(next);
    };

    const moveAt = (idx, delta) => {
        const target = idx + delta;
        if (target < 0 || target >= list.length) return;
        const next = [...list];
        const tmp = next[idx];
        next[idx] = next[target];
        next[target] = tmp;
        const rk = [...rowKeysRef.current];
        const tmpK = rk[idx];
        rk[idx] = rk[target];
        rk[target] = tmpK;
        rowKeysRef.current = rk;
        onChange(next);
    };

    const removeAt = (idx) => {
        if (list.length <= minItems) return;
        rowKeysRef.current = rowKeysRef.current.filter((_, i) => i !== idx);
        onChange(list.filter((_, i) => i !== idx));
    };

    const addItem = () => {
        if (maxItems > 0 && list.length >= maxItems) return;
        rowKeysRef.current = [...rowKeysRef.current, `elr-${++keySeqRef.current}`];
        onChange([...list, '']);
    };

    return (
        <div className="sup-edit-table-wrap" data-testid={testId}>
            <table className="sup-edit-table q-table q-table--compact">
                <thead>
                    <tr>
                        <th className="sup-col-prefix">{prefixHeader}</th>
                        <th>{valueHeader}</th>
                        <th className="sup-col-act">排序 / 操作</th>
                    </tr>
                </thead>
                <tbody>
                    {list.length === 0 ? (
                        <tr>
                            <td colSpan={3} style={{ textAlign: 'center', padding: '14px 12px' }}>
                                <span className="q-subtle">暂无配置条目，请点击下方按钮添加</span>
                            </td>
                        </tr>
                    ) : (
                        list.map((val, idx) => (
                            <tr
                                key={rowKeysRef.current[idx] || idx}
                                className="q-row sup-stagger-item"
                                style={{ '--sup-i': idx }}
                            >
                                <td className="sup-col-prefix">
                                    <span className="q-mono q-muted">{getPrefix(idx)}</span>
                                </td>
                                <td>
                                    <Input
                                        value={val}
                                        onChange={(e) => updateAt(idx, e.target.value)}
                                        placeholder={placeholder}
                                    />
                                </td>
                                <td className="sup-col-act">
                                    <div className="q-actions">
                                        <IconButton
                                            icon="chevronUp"
                                            label="上移"
                                            size="sm"
                                            disabled={idx === 0}
                                            onClick={() => moveAt(idx, -1)}
                                        />
                                        <IconButton
                                            icon="chevronDown"
                                            label="下移"
                                            size="sm"
                                            disabled={idx === list.length - 1}
                                            onClick={() => moveAt(idx, 1)}
                                        />
                                        <IconButton
                                            icon="trash"
                                            label="删除"
                                            size="sm"
                                            disabled={list.length <= minItems}
                                            onClick={() => removeAt(idx)}
                                        />
                                    </div>
                                </td>
                            </tr>
                        ))
                    )}
                </tbody>
            </table>
            <div>
                <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    icon="plus"
                    disabled={maxItems > 0 && list.length >= maxItems}
                    onClick={addItem}
                >
                    {addLabel}
                </Button>
            </div>
        </div>
    );
}
