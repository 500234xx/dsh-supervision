// 共享青衡分页组件与状态 Hook（全仓长表格与长列表统一复用，零原生 select、自动防越界复位、单页小列表自动隐身）
import React, { useEffect, useMemo, useState } from 'react';
import { Button, Icon } from '@dsh-web/ui';

export function usePagination(
    items,
    { defaultPageSize = 15, pageSizeOptions = [15, 30, 50], resetKey = '' } = {},
) {
    const list = Array.isArray(items) ? items : [];
    const [page, setPage] = useState(1);
    const [pageSize, setPageSize] = useState(defaultPageSize);

    useEffect(() => {
        setPage(1);
    }, [resetKey]);

    const total = list.length;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const safePage = Math.min(Math.max(1, page), totalPages);

    useEffect(() => {
        if (page > totalPages) {
            setPage(totalPages);
        }
    }, [page, totalPages]);

    const startIndex = total === 0 ? 0 : (safePage - 1) * pageSize;
    const endIndex = Math.min(total, startIndex + pageSize);

    const pageItems = useMemo(
        () => list.slice(startIndex, endIndex),
        [list, startIndex, endIndex],
    );

    const handlePageSizeChange = (nextSize) => {
        const n = Number(nextSize) || defaultPageSize;
        setPageSize(n);
        setPage(1);
    };

    return {
        page: safePage,
        setPage,
        pageSize,
        setPageSize: handlePageSizeChange,
        pageSizeOptions,
        total,
        totalPages,
        startIndex,
        endIndex,
        pageItems,
    };
}

function buildPageTokens(page, totalPages) {
    if (totalPages <= 7) {
        return Array.from({ length: totalPages }, (_, i) => i + 1);
    }
    const tokens = [1];
    const left = Math.max(2, page - 1);
    const right = Math.min(totalPages - 1, page + 1);
    if (left > 2) tokens.push('ellipsis-l');
    for (let p = left; p <= right; p += 1) {
        tokens.push(p);
    }
    if (right < totalPages - 1) tokens.push('ellipsis-r');
    tokens.push(totalPages);
    return tokens;
}

export function Pagination({
    total = 0,
    page = 1,
    pageSize = 15,
    onPageChange,
    onPageSizeChange,
    pageSizeOptions = [15, 30, 50],
    unit = '条',
    alwaysShow = false,
    testId,
}) {
    const minOption = pageSizeOptions.length > 0 ? Math.min(...pageSizeOptions) : pageSize;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    const safePage = Math.min(Math.max(1, page), totalPages);

    if (total === 0) return null;
    if (!alwaysShow && total <= minOption && pageSize <= minOption) return null;

    const start = (safePage - 1) * pageSize + 1;
    const end = Math.min(total, safePage * pageSize);
    const tokens = buildPageTokens(safePage, totalPages);

    return (
        <nav
            className="sup-pagination"
            aria-label="列表分页导航"
            data-testid={testId || 'sup-pagination'}
        >
            <div className="sup-pagination__meta">
                <span>
                    共 <strong className="q-mono">{total}</strong> {unit}
                </span>
                <span className="sup-pagination__sep" aria-hidden="true">·</span>
                <span className="q-mono">{`第 ${start}–${end} ${unit}`}</span>
            </div>

            <div className="sup-pagination__controls">
                {onPageSizeChange && pageSizeOptions.length > 1 ? (
                    <div className="sup-pagination__sizes" role="group" aria-label="每页条数">
                        {pageSizeOptions.map((sz) => {
                            const active = sz === pageSize;
                            return (
                                <button
                                    key={sz}
                                    type="button"
                                    className="sup-pagination__size-btn"
                                    data-active={active ? 'true' : undefined}
                                    aria-pressed={active}
                                    onClick={() => onPageSizeChange(sz)}
                                    data-testid={testId ? `${testId}-size-${sz}` : undefined}
                                >
                                    {`${sz}/页`}
                                </button>
                            );
                        })}
                    </div>
                ) : null}

                {totalPages > 1 ? (
                    <div className="sup-pagination__pages">
                        <Button
                            size="sm"
                            variant="ghost"
                            icon="chevronLeft"
                            disabled={safePage <= 1}
                            onClick={() => onPageChange?.(safePage - 1)}
                            data-testid={testId ? `${testId}-prev` : undefined}
                        >
                            上一页
                        </Button>
                        {tokens.map((tk) =>
                            typeof tk === 'string' ? (
                                <span key={tk} className="sup-pagination__ellipsis" aria-hidden="true">
                                    …
                                </span>
                            ) : (
                                <button
                                    key={tk}
                                    type="button"
                                    className="sup-pagination__page-btn q-mono"
                                    data-active={tk === safePage ? 'true' : undefined}
                                    aria-current={tk === safePage ? 'page' : undefined}
                                    onClick={() => onPageChange?.(tk)}
                                    data-testid={testId ? `${testId}-page-${tk}` : undefined}
                                >
                                    {tk}
                                </button>
                            ),
                        )}
                        <Button
                            size="sm"
                            variant="ghost"
                            disabled={safePage >= totalPages}
                            onClick={() => onPageChange?.(safePage + 1)}
                            data-testid={testId ? `${testId}-next` : undefined}
                        >
                            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                                <span>下一页</span>
                                <Icon name="chevronRight" size={14} />
                            </span>
                        </Button>
                    </div>
                ) : null}
            </div>
        </nav>
    );
}
