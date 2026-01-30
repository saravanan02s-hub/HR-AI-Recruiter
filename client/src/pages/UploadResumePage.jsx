import React, { useState, useEffect } from 'react';
import { Upload, FileText, X, CheckCircle, AlertCircle, Loader, Minimize2 } from 'lucide-react';
import { getApiUrl, API_ENDPOINTS } from '../config/api';
import './UploadResumePage.css';

const MAX_FILES = 10;

const UploadResumePage = () => {
    const [jobs, setJobs] = useState([]);
    const [selectedJob, setSelectedJob] = useState('');
    const [files, setFiles] = useState([]);
    const [customPrompt, setCustomPrompt] = useState('');
    const [showCustomPrompt, setShowCustomPrompt] = useState(false);
    const [error, setError] = useState('');
    const [dragActive, setDragActive] = useState(false);
    
    // Upload progress tracking
    const [uploading, setUploading] = useState(false);
    const [uploadQueue, setUploadQueue] = useState([]);
    const [minimized, setMinimized] = useState(false);
    
    // Duplicate checking
    const [checkingDuplicates, setCheckingDuplicates] = useState(false);
    const [duplicateData, setDuplicateData] = useState(null);
    const [showDuplicateModal, setShowDuplicateModal] = useState(false);
    const [duplicateAction, setDuplicateAction] = useState('skip');

    useEffect(() => {
        fetchJobs();
    }, []);

    const fetchJobs = async () => {
        try {
            const response = await fetch(getApiUrl(`${API_ENDPOINTS.JOBS}?active_only=true`), {
                credentials: 'include'
            });
            if (response.ok) {
                const data = await response.json();
                setJobs(data.jobs || []);
            }
        } catch (err) {
            console.error('Error fetching jobs:', err);
        }
    };

    const validateFile = (file) => {
        const allowedTypes = ['application/pdf', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'];
        return allowedTypes.includes(file.type);
    };

    const handleFileSelect = (selectedFiles) => {
        const fileArray = Array.from(selectedFiles);
        const validFiles = fileArray.filter(validateFile);
        
        if (validFiles.length !== fileArray.length) {
            setError('Some files were skipped. Only PDF and DOCX files are accepted.');
        } else {
            setError('');
        }

        const totalFiles = files.length + validFiles.length;
        if (totalFiles > MAX_FILES) {
            setError(`Maximum ${MAX_FILES} files allowed. Only first ${MAX_FILES - files.length} files will be added.`);
            const remainingSlots = MAX_FILES - files.length;
            setFiles([...files, ...validFiles.slice(0, remainingSlots)]);
        } else {
            setFiles([...files, ...validFiles]);
        }
    };

    const removeFile = (index) => {
        setFiles(files.filter((_, i) => i !== index));
        setError('');
    };

    const handleDrag = (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (e.type === "dragenter" || e.type === "dragover") {
            setDragActive(true);
        } else if (e.type === "dragleave") {
            setDragActive(false);
        }
    };

    const handleDrop = (e) => {
        e.preventDefault();
        e.stopPropagation();
        setDragActive(false);
        
        if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
            handleFileSelect(e.dataTransfer.files);
        }
    };

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError('');

        if (!selectedJob || files.length === 0) {
            setError('Please select a job and upload at least one resume');
            return;
        }

        // First, check for duplicates
        setCheckingDuplicates(true);
        
        try {
            const formData = new FormData();
            files.forEach(file => {
                formData.append('files', file);
            });

            const response = await fetch(getApiUrl('/api/applications/bulk/check-duplicates'), {
                method: 'POST',
                credentials: 'include',
                body: formData
            });

            if (!response.ok) {
                throw new Error('Failed to check for duplicates');
            }

            const data = await response.json();
            setDuplicateData(data);
            setCheckingDuplicates(false);
            
            // If there are duplicates, show modal
            if (data.duplicate_count > 0) {
                setShowDuplicateModal(true);
            } else {
                // No duplicates, proceed with upload
                proceedWithUpload('skip');
            }
            
        } catch (err) {
            setError(err.message || 'Failed to check duplicates');
            setCheckingDuplicates(false);
        }
    };

    const proceedWithUpload = async (action) => {
        setShowDuplicateModal(false);
        setUploading(true);
        
        try {
            const formData = new FormData();
            formData.append('job_id', selectedJob);
            formData.append('duplicate_action', action);
            
            // Append all files
            files.forEach(file => {
                formData.append('files', file);
            });
            
            if (customPrompt && customPrompt.trim()) {
                formData.append('custom_prompt', customPrompt.trim());
            }

            const response = await fetch(getApiUrl('/api/applications/bulk'), {
                method: 'POST',
                credentials: 'include',
                body: formData
            });

            if (!response.ok) {
                const errorData = await response.json();
                throw new Error(errorData.detail || 'Failed to start bulk upload');
            }

            const data = await response.json();
            const batchId = data.batch_id;
            
            // Initialize upload queue
            const queue = files.map((file, index) => ({
                id: index,
                fileName: file.name,
                status: 'queued',
                progress: 0,
                result: null,
                error: null
            }));
            setUploadQueue(queue);
            
            // Start polling for status
            pollBatchStatus(batchId);
            
        } catch (err) {
            setError(err.message || 'Failed to upload resumes');
            setUploading(false);
        }
    };

    const pollBatchStatus = async (batchId) => {
        const pollInterval = setInterval(async () => {
            try {
                const response = await fetch(getApiUrl(`/api/applications/bulk/${batchId}/status`), {
                    credentials: 'include'
                });
                
                if (response.ok) {
                    const status = await response.json();
                    
                    // Update queue with latest status
                    setUploadQueue(status.items);
                    
                    // Check if all processing is complete
                    const allDone = status.completed + status.failed === status.total;
                    
                    if (allDone) {
                        clearInterval(pollInterval);
                        setUploading(false);
                        
                        // Clear files after completion
                        setTimeout(() => {
                            setFiles([]);
                        }, 2000);
                    }
                }
            } catch (err) {
                console.error('Error polling status:', err);
            }
        }, 1000); // Poll every second
    };

    const getQueueStats = () => {
        const completed = uploadQueue.filter(item => item.status === 'completed').length;
        const failed = uploadQueue.filter(item => item.status === 'failed').length;
        const processing = uploadQueue.filter(item => item.status === 'processing').length;
        const queued = uploadQueue.filter(item => item.status === 'queued').length;
        return { completed, failed, processing, queued, total: uploadQueue.length };
    };

    const stats = getQueueStats();

    return (
        <div className="upload-resume-page">
            <div className="page-header">
                <h1>Upload Resumes</h1>
                <p>Upload and analyze up to {MAX_FILES} candidate resumes against job requirements.</p>
            </div>

            <div className="upload-container">
                <form onSubmit={handleSubmit} className="upload-form">
                    <div className="form-section">
                        <label>Select Job Role *</label>
                        <select 
                            value={selectedJob} 
                            onChange={(e) => setSelectedJob(e.target.value)} 
                            required
                            disabled={uploading}
                        >
                            <option value="">-- Choose a Role --</option>
                            {jobs.map(job => (
                                <option key={job.id} value={job.id}>
                                    {job.title} - {job.location}
                                </option>
                            ))}
                        </select>
                    </div>

                    <div className="form-section">
                        <label>Upload Resumes * (Max {MAX_FILES} files)</label>
                        <div 
                            className={`file-drop-zone ${dragActive ? 'drag-active' : ''} ${files.length >= MAX_FILES ? 'disabled' : ''}`}
                            onDragEnter={handleDrag}
                            onDragLeave={handleDrag}
                            onDragOver={handleDrag}
                            onDrop={handleDrop}
                        >
                            <Upload size={48} className="upload-icon" />
                            <p className="drop-text">Drag and drop resumes here</p>
                            <p className="drop-subtext">or</p>
                            <label className="file-select-btn">
                                Browse Files
                                <input 
                                    type="file" 
                                    accept=".pdf,.docx" 
                                    multiple
                                    onChange={(e) => handleFileSelect(e.target.files)}
                                    disabled={uploading || files.length >= MAX_FILES}
                                    style={{ display: 'none' }}
                                />
                            </label>
                            <p className="help-text">PDF or DOCX files only • {files.length}/{MAX_FILES} files selected</p>
                        </div>

                        {files.length > 0 && (
                            <div className="selected-files">
                                <h4>Selected Files ({files.length})</h4>
                                <div className="files-list">
                                    {files.map((file, index) => (
                                        <div key={index} className="file-item">
                                            <FileText size={20} />
                                            <span className="file-name">{file.name}</span>
                                            <span className="file-size">{(file.size / 1024).toFixed(1)} KB</span>
                                            <button 
                                                type="button" 
                                                onClick={() => removeFile(index)}
                                                className="remove-file-btn"
                                                disabled={uploading}
                                            >
                                                <X size={16} />
                                            </button>
                                        </div>
                                    ))}
                                </div>
                            </div>
                        )}
                    </div>

                    <div className="form-section custom-prompt-section">
                        <div className="custom-prompt-header">
                            <label>Custom ATS Evaluation Prompt (Optional)</label>
                            <button 
                                type="button" 
                                className="toggle-prompt-btn"
                                onClick={() => setShowCustomPrompt(!showCustomPrompt)}
                                disabled={uploading}
                            >
                                {showCustomPrompt ? '− Hide' : '+ Add Custom Prompt'}
                            </button>
                        </div>
                        {showCustomPrompt && (
                            <>
                                <textarea
                                    value={customPrompt}
                                    onChange={(e) => setCustomPrompt(e.target.value)}
                                    placeholder="Enter your custom evaluation criteria..."
                                    rows="6"
                                    className="custom-prompt-textarea"
                                    disabled={uploading}
                                />
                                <p className="help-text">
                                    💡 This prompt will be applied to all uploaded resumes
                                </p>
                            </>
                        )}
                    </div>

                    {error && <div className="error-message">{error}</div>}

                    <button type="submit" disabled={uploading || checkingDuplicates || files.length === 0 || !selectedJob}>
                        {checkingDuplicates ? 'Checking for duplicates...' : uploading ? 'Processing...' : `Upload & Process ${files.length} Resume${files.length !== 1 ? 's' : ''}`}
                    </button>
                </form>
            </div>

            {/* Duplicate Modal */}
            {showDuplicateModal && duplicateData && (
                <div className="modal-overlay">
                    <div className="modal-content">
                        <h2>Duplicate Candidates Found</h2>
                        <p className="modal-description">
                            {duplicateData.duplicate_count} candidate(s) already exist in the database.
                            How would you like to proceed?
                        </p>
                        
                        <div className="duplicate-list">
                            {duplicateData.duplicates.map((dup, idx) => (
                                <div key={idx} className="duplicate-item">
                                    <FileText size={16} />
                                    <div className="duplicate-info">
                                        <strong>{dup.fileName}</strong>
                                        <span>{dup.email}</span>
                                        <span className="existing-note">Existing: {dup.existingName}</span>
                                    </div>
                                </div>
                            ))}
                        </div>

                        <div className="modal-actions">
                            <button 
                                className="modal-btn btn-skip"
                                onClick={() => proceedWithUpload('skip')}
                            >
                                Skip Duplicates
                                <span className="btn-description">Only upload new candidates</span>
                            </button>
                            <button 
                                className="modal-btn btn-overwrite"
                                onClick={() => proceedWithUpload('overwrite')}
                            >
                                Overwrite Existing
                                <span className="btn-description">Update existing candidates with new data</span>
                            </button>
                            <button 
                                className="modal-btn btn-cancel"
                                onClick={() => setShowDuplicateModal(false)}
                            >
                                Cancel
                            </button>
                        </div>
                    </div>
                </div>
            )}

            {/* Upload Progress Panel */}
            {uploadQueue.length > 0 && (
                <div className={`upload-progress-panel ${minimized ? 'minimized' : ''}`}>
                    <div className="progress-header">
                        <div className="progress-title">
                            <Loader size={18} className={uploading ? 'spinning' : ''} />
                            <span>
                                {uploading 
                                    ? `Processing ${stats.processing > 0 ? stats.processing : stats.queued} of ${stats.total} resumes...`
                                    : `Upload Complete: ${stats.completed}/${stats.total} successful`
                                }
                            </span>
                        </div>
                        <button 
                            className="minimize-btn"
                            onClick={() => setMinimized(!minimized)}
                        >
                            <Minimize2 size={16} />
                        </button>
                    </div>

                    {!minimized && (
                        <>
                            <div className="progress-stats">
                                <div className="stat-item completed">
                                    <CheckCircle size={16} />
                                    <span>{stats.completed} Completed</span>
                                </div>
                                {stats.failed > 0 && (
                                    <div className="stat-item failed">
                                        <AlertCircle size={16} />
                                        <span>{stats.failed} Failed</span>
                                    </div>
                                )}
                                {stats.queued > 0 && (
                                    <div className="stat-item queued">
                                        <span>{stats.queued} Queued</span>
                                    </div>
                                )}
                            </div>

                            <div className="progress-list">
                                {uploadQueue.map((item) => (
                                    <div key={item.id} className={`progress-item status-${item.status}`}>
                                        <div className="progress-item-header">
                                            <div className="progress-item-info">
                                                {item.status === 'processing' && <Loader size={14} className="spinning" />}
                                                {item.status === 'completed' && <CheckCircle size={14} />}
                                                {item.status === 'failed' && <AlertCircle size={14} />}
                                                {item.status === 'queued' && <div className="queued-dot" />}
                                                <span className="file-name">{item.fileName}</span>
                                            </div>
                                            {item.result && (
                                                <span className={`score-badge score-${item.result.match_score >= 70 ? 'high' : item.result.match_score >= 50 ? 'mid' : 'low'}`}>
                                                    {item.result.match_score}%
                                                </span>
                                            )}
                                        </div>
                                        {item.error && (
                                            <p className="error-text">{item.error}</p>
                                        )}
                                        {item.result && (
                                            <p className="status-text">{item.result.status}</p>
                                        )}
                                    </div>
                                ))}
                            </div>
                        </>
                    )}
                </div>
            )}
        </div>
    );
};

export default UploadResumePage;
