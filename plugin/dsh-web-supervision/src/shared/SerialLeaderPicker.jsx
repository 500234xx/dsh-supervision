// 多人并排选择器（支持并排展示与一致排序，无序号与箭头）
import React, { useMemo } from 'react';
import { IconButton, PersonPicker } from '@dsh-web/ui';
import { uName } from '../lib/helpers.js';

export function SerialLeaderPicker({
    users = [],
    preferDeptName = '',
    value = [],
    onChange,
    placeholder = '选择人员',
    ariaLabel = '已选人员',
    disabled = false,
    testId,
}) {
    const orderedList = useMemo(() => {
        const raw = Array.isArray(value) ? value.filter(Boolean) : [];
        if (raw.length <= 1) return raw;
        const userMap = new Map();
        for (const u of users || []) {
            if (u?.username) userMap.set(u.username, u);
        }
        const pref = String(preferDeptName || '').trim();
        return [...raw].sort((a, b) => {
            const ua = userMap.get(a);
            const ub = userMap.get(b);
            if (pref) {
                const aIn = String(ua?.dept_name || '').trim() === pref ? 0 : 1;
                const bIn = String(ub?.dept_name || '').trim() === pref ? 0 : 1;
                if (aIn !== bIn) return aIn - bIn;
            }
            const la = ua?.display_name || ua?.real_name || uName(a);
            const lb = ub?.display_name || ub?.real_name || uName(b);
            return String(la).localeCompare(String(lb), 'zh-CN');
        });
    }, [value, users, preferDeptName]);

    const removeItem = (uname) => {
        onChange?.(orderedList.filter((item) => item !== uname));
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <PersonPicker
                multiple
                users={users}
                preferDeptName={preferDeptName}
                value={orderedList}
                onChange={onChange}
                placeholder={placeholder}
                disabled={disabled}
                testId={testId}
            />
            {orderedList.length > 0 ? (
                <div className="sup-serial-chain" aria-label={ariaLabel}>
                    {orderedList.map((uname, idx) => (
                        <span
                            key={uname}
                            className="sup-serial-chip sup-stagger-item"
                            style={{ '--sup-i': idx }}
                        >
                            <span className="sup-serial-chip__name">{uName(uname)}</span>
                            {!disabled ? (
                                <IconButton
                                    size="sm"
                                    icon="x"
                                    className="sup-serial-chip__btn"
                                    label={`移除 ${uName(uname)}`}
                                    onClick={() => removeItem(uname)}
                                />
                            ) : null}
                        </span>
                    ))}
                </div>
            ) : null}
        </div>
    );
}
