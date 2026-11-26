import React, { useState } from 'react';
import { Button, Field, PersonPicker, useToast } from '@dsh-web/ui';
import { supApi } from '../../../app/api.js';

export function AssignForm({ taskId, action, catFields, personList, onDone }) {
    const toast = useToast();
    const [executor, setExecutor] = useState(action.prefill_executor || '');
    const [supervisorHead, setSupervisorHead] = useState(action.prefill_supervisor_head || '');
    const [deptHead, setDeptHead] = useState(action.prefill_dept_head || '');
    const [busy, setBusy] = useState(false);

    const showSupHead = catFields?.supervisor_head !== false;
    const showDeptHead = catFields?.dept_head !== false;

    const handleSubmit = async (e) => {
        e.preventDefault();
        if (!executor) {
            toast?.('请选择本支线具体执行人', 'danger');
            return;
        }
        setBusy(true);
        try {
            await supApi(`/tasks/${taskId}/branches/${action.dept_id}/assign`, {
                method: 'POST',
                body: {
                    executor,
                    supervisor_head: showSupHead ? supervisorHead : null,
                    dept_head: showDeptHead ? deptHead : null,
                },
            });
            toast?.('已指派具体执行人');
            await onDone();
        } catch (err) {
            toast?.(err.message || '指派失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    return (
        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="sup-kv-grid">
                <Field label="具体执行人" required>
                    <PersonPicker
                        users={personList}
                        preferDeptName={action.dept_name}
                        value={executor}
                        onChange={setExecutor}
                        allowClear={false}
                        placeholder="选择具体执行人"
                        testId="sup-assign-executor"
                    />
                </Field>
                {showSupHead ? (
                    <Field label="任务监管主任（可选）">
                        <PersonPicker
                            users={personList}
                            preferDeptName={action.dept_name}
                            value={supervisorHead}
                            onChange={setSupervisorHead}
                            placeholder="不设可留空"
                            testId="sup-assign-suphead"
                        />
                    </Field>
                ) : null}
                {showDeptHead ? (
                    <Field label="部门负责人" required>
                        <PersonPicker
                            users={personList}
                            preferDeptName={action.dept_name}
                            value={deptHead}
                            onChange={setDeptHead}
                            allowClear={false}
                            placeholder="确认部门负责人"
                            testId="sup-assign-depthead"
                        />
                    </Field>
                ) : null}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <Button type="submit" variant="primary" busy={busy} data-testid="sup-assign-submit">
                    确认指派
                </Button>
            </div>
        </form>
    );
}
