import { useState, useCallback } from 'react';

let exportIdCounter = 0;

export const useExportManager = () => {
    const [exports, setExports] = useState([]);

    const addExport = useCallback((count, type) => {
        const id = ++exportIdCounter;
        const newExport = {
            id,
            count,
            type,
            status: 'processing',
            progress: 0,
            eta: null,
            filename: null,
            error: null,
            startTime: Date.now()
        };

        setExports(prev => [...prev, newExport]);
        return id;
    }, []);

    const updateExport = useCallback((id, updates) => {
        setExports(prev => prev.map(exp => 
            exp.id === id ? { ...exp, ...updates } : exp
        ));
    }, []);

    const removeExport = useCallback((id) => {
        setExports(prev => prev.filter(exp => exp.id !== id));
    }, []);

    const completeExport = useCallback((id, filename) => {
        setExports(prev => prev.map(exp => 
            exp.id === id 
                ? { ...exp, status: 'completed', progress: 100, filename, eta: null }
                : exp
        ));

        // Auto-remove after 5 seconds
        setTimeout(() => {
            removeExport(id);
        }, 5000);
    }, [removeExport]);

    const failExport = useCallback((id, error) => {
        setExports(prev => prev.map(exp => 
            exp.id === id 
                ? { ...exp, status: 'error', error, eta: null }
                : exp
        ));

        // Auto-remove after 8 seconds
        setTimeout(() => {
            removeExport(id);
        }, 8000);
    }, [removeExport]);

    return {
        exports,
        addExport,
        updateExport,
        completeExport,
        failExport,
        removeExport
    };
};
