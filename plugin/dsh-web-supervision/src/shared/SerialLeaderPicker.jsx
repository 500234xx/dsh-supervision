// 多位领导并排选择器（并行会签，纯姓名并排展示，无序号与箭头）
import React from 'react';
import { Icon, PersonPicker } from '@dsh-web/ui';
import { uName } from '../lib/helpers.js';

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
                <div className="sup-serial-chain" aria-label="已选审批领导">
                    {list.map((uname, idx) => (
                        <span key={uname} className="sup-serial-chip">
                            <span className="sup-serial-chip__name">{uName(uname)}</span>
                            {!disabled ? (
                                <button
                                    type="button"
                                    className="sup-serial-chip__btn"
                                    title="移除"
                                    aria-label={`移除 ${uName(uname)}`}
                                    onClick={() => removeItem(idx)}
                                >
                                    <Icon name="x" size={12} />
                                </button>
                            ) : null}
                        </span>
                    ))}
                </div>
            ) : null}
        </div>
    );
}
