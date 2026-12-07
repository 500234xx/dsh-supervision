// 督办场景 @dsh-web/ui 薄适配层：保留全部共享青衡组件，统一定制必填红星 `*` 并透传 `?` HelpTip 气泡。
import React from 'react';
import { HelpTip } from '@dsh-web/ui-base';

export * from '@dsh-web/ui-base';

export function Field({
    label,
    helpTip,
    hint,
    error,
    required = false,
    className = '',
    children,
}) {
    return (
        <div className={`q-field sup-field ${className}`.trim()}>
            {label ? (
                <label className="q-field__label">
                    <span>
                        {label}
                        {required ? (
                            <span className="sup-field-req" aria-hidden="true">
                                {' '}
                                *
                            </span>
                        ) : null}
                    </span>
                    {helpTip ? <HelpTip text={helpTip} /> : null}
                </label>
            ) : null}
            {children}
            {error ? (
                <div className="q-field__error">{error}</div>
            ) : hint ? (
                <div className="q-field__hint">{hint}</div>
            ) : null}
        </div>
    );
}
