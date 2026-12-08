// 任务类别自定义扩展字段网格（手工立项与专责维护抽屉共用，日期型统一使用纯中文 DatePickerCn）
import React from 'react';
import { Combobox, Field, Input, NumberStepper, PersonPicker } from '@dsh-web/ui';
import { DatePickerCn } from '../../shared/ChineseDateInputs.jsx';

export function CustomFieldsGrid({ customFields = [], extra = {}, personList = [], enabledDepts = [], onChange }) {
    if (!customFields.length) return null;

    return (
        <div className="sup-kv-grid">
            {customFields.map((cf) => (
                <Field key={cf.key} label={cf.label} required={cf.required}>
                    {cf.type === 'select' ? (
                        <Combobox
                            allowClear={!cf.required}
                            value={extra[cf.key] || ''}
                            onChange={(v) => onChange(cf.key, v)}
                            options={(cf.options || []).map((o) => ({ value: o, label: o }))}
                        />
                    ) : cf.type === 'user' ? (
                        <PersonPicker
                            users={personList}
                            value={extra[cf.key] || ''}
                            onChange={(v) => onChange(cf.key, v)}
                        />
                    ) : cf.type === 'dept' ? (
                        <Combobox
                            allowClear={!cf.required}
                            searchable
                            value={extra[cf.key] != null ? String(extra[cf.key]) : ''}
                            onChange={(v) => onChange(cf.key, v)}
                            options={enabledDepts.map((d) => ({ value: String(d.id), label: d.name }))}
                        />
                    ) : cf.type === 'date' ? (
                        <DatePickerCn
                            value={extra[cf.key] || ''}
                            onChange={(v) => onChange(cf.key, v)}
                            allowClear={!cf.required}
                        />
                    ) : cf.type === 'number' ? (
                        <NumberStepper
                            value={extra[cf.key] ?? ''}
                            onChange={(v) => onChange(cf.key, v)}
                        />
                    ) : (
                        <Input
                            type="text"
                            value={extra[cf.key] || ''}
                            onChange={(e) => onChange(cf.key, e.target.value)}
                        />
                    )}
                </Field>
            ))}
        </div>
    );
}
