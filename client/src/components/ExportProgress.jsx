import React from 'react';
import { Download, CheckCircle, AlertCircle, Loader } from 'lucide-react';
import './ExportProgress.css';

const ExportProgress = ({ exports }) => {
    if (!exports || exports.length === 0) return null;

    return (
        <div className="export-progress-container">
            {exports.map((exportItem) => (
                <div 
                    key={exportItem.id} 
                    className={`export-toast ${exportItem.status}`}
                >
                    <div className="export-icon">
                        {exportItem.status === 'processing' && (
                            <Loader size={20} className="spinning" />
                        )}
                        {exportItem.status === 'completed' && (
                            <CheckCircle size={20} />
                        )}
                        {exportItem.status === 'error' && (
                            <AlertCircle size={20} />
                        )}
                    </div>
                    
                    <div className="export-content">
                        <div className="export-title">
                            {exportItem.status === 'processing' && `Exporting ${exportItem.count} assessment(s)...`}
                            {exportItem.status === 'completed' && `Export completed!`}
                            {exportItem.status === 'error' && `Export failed`}
                        </div>
                        
                        {exportItem.status === 'processing' && (
                            <>
                                <div className="export-progress-bar">
                                    <div 
                                        className="export-progress-fill" 
                                        style={{ width: `${exportItem.progress}%` }}
                                    />
                                </div>
                                <div className="export-details">
                                    <span>{exportItem.progress}% complete</span>
                                    {exportItem.eta && (
                                        <span className="export-eta">
                                            ETA: {exportItem.eta}s
                                        </span>
                                    )}
                                </div>
                            </>
                        )}
                        
                        {exportItem.status === 'completed' && (
                            <div className="export-success">
                                {exportItem.filename} downloaded successfully
                            </div>
                        )}
                        
                        {exportItem.status === 'error' && (
                            <div className="export-error">
                                {exportItem.error || 'An error occurred during export'}
                            </div>
                        )}
                    </div>
                    
                    {exportItem.status === 'completed' && (
                        <button 
                            className="export-close"
                            onClick={() => exportItem.onClose && exportItem.onClose(exportItem.id)}
                        >
                            ×
                        </button>
                    )}
                </div>
            ))}
        </div>
    );
};

export default ExportProgress;
