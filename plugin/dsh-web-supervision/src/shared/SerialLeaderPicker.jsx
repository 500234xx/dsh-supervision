// 多人领导串行顺位选择器：显式展示「① 张三 → ② 李四」串行审批顺位并支持左移/右移微调顺序
import React from 'react';
import { IconButton, PersonPicker } from '@dsh-web/ui';
import { rankGlyph, uName } from '../lib/helpers.js';

export function SerialLeaderPicker({
    users = [],
    preferDeptName = '',
    value = [],
    onChange,
    placeholder = '选择审批领导',
    disabled = false,
    testId,
}) {
    const list = Array.isArray(value) ? value.filter(Boolean) : [];

    const moveItem = (idx, dir) => {
        const target = idx + dir;
        if (target < 0 || target >= list.length) return;
        const next = [...list];
        const [picked] = next.splice(idx, 1);
        next.splice(target, 0, picked);
        onChange?.(next);
    };

    const removeItem = (idx) => {
        onChange?.(list.filter((_, i) => i !== idx));
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <PersonPicker
                multiple
                users={users}
                preferDeptName={preferDeptName}
                value={list}
                onChange={onChange}
                placeholder={placeholder}
                disabled={disabled}
                testId={testId}
            />
            {list.length > 0 ? (
                <div className="sup-serial-chain" aria-label="串行审批顺位">
                    {list.map((uname, idx) => (
                        <React.Fragment key={uname}>
                            {idx > 0 ? <span className="sup-serial-chain__arrow">→</span> : null}
                            <span
                                className="sup-serial-chip sup-stagger-item"
                                style={{ '--sup-i': idx }}
                            >
                                <span className="sup-serial-chip__rank">{rankGlyph(idx)}</span>
                                <span className="sup-serial-chip__name">{uName(uname)}</span>
                                {!disabled && list.length > 1 ? (
                                    <span className="sup-serial-chip__moves">
                                        <IconButton
                                            size="sm"
                                            icon="chevronLeft"
                                            className="sup-serial-chip__btn"
                                            disabled={idx === 0}
                                            label={`${uName(uname)} 顺位前移`}
                                            onClick={() => moveItem(idx, -1)}
                                        />
                                        <IconButton
                                            size="sm"
                                            icon="chevronRight"
                                            className="sup-serial-chip__btn"
                                            disabled={idx === list.length - 1}
                                            label={`${uName(uname)} 顺位后移`}
                                            onClick={() => moveItem(idx, 1)}
                                        />
                                    </span>
                                ) : null}
                                {!disabled ? (
                                    <IconButton
                                        size="sm"
                                        icon="x"
                                        className="sup-serial-chip__btn"
                                        label={`移除 ${uName(uname)}`}
                                        onClick={() => removeItem(idx)}
                                    />
                                ) : null}
                            </span>
                        </React.Fragment>
                    ))}
                </div>
            ) : null}
        </div>
    );
}
