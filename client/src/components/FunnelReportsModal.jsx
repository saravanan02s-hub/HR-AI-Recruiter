import React, { useState } from 'react';
import { X, Download, Calendar, FileText, Users, TrendingUp, BarChart } from 'lucide-react';
import { getApiUrl } from '../config/api';
import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';
import './FunnelReportsModal.css';

const FunnelReportsModal = ({ isOpen, onClose }) => {
    const [selectedReport, setSelectedReport] = useState(null);
    const [startDate, setStartDate] = useState('');
    const [endDate, setEndDate] = useState('');
    const [loading, setLoading] = useState(false);

    const reportTypes = [
        {
            id: 'overall-detailed',
            title: 'Overall Detailed Report',
            description: 'Individual candidate journey through recruitment funnel',
            icon: <Users size={24} />,
            color: '#3B82F6'
        },
        {
            id: 'overall-summary',
            title: 'Overall Summary Report',
            description: 'Aggregated company-wide recruitment statistics',
            icon: <TrendingUp size={24} />,
            color: '#10B981'
        },
        {
            id: 'recruiter-detailed',
            title: 'Recruiter Detailed Report',
            description: 'Candidates grouped by HR hierarchy',
            icon: <FileText size={24} />,
            color: '#F59E0B'
        },
        {
            id: 'recruiter-summary',
            title: 'Recruiter Summary Report',
            description: 'Aggregated stats per recruiter by role',
            icon: <BarChart size={24} />,
            color: '#8B5CF6'
        }
    ];

    const handleReportSelect = (reportId) => {
        setSelectedReport(reportId);
        // Set default dates (last 30 days)
        const end = new Date();
        const start = new Date();
        start.setDate(start.getDate() - 30);
        setEndDate(end.toISOString().split('T')[0]);
        setStartDate(start.toISOString().split('T')[0]);
    };

    const handleBack = () => {
        setSelectedReport(null);
        setStartDate('');
        setEndDate('');
    };

    const getApiEndpoint = (reportId) => {
        const endpoints = {
            'overall-detailed': '/api/reports/funnel/overall/detailed',
            'overall-summary': '/api/reports/funnel/overall/summary',
            'recruiter-detailed': '/api/reports/funnel/recruiter/detailed',
            'recruiter-summary': '/api/reports/funnel/recruiter/summary'
        };
        return endpoints[reportId];
    };

    const downloadCSV = async () => {
        if (!selectedReport || !startDate || !endDate) return;
        
        setLoading(true);
        try {
            const endpoint = getApiEndpoint(selectedReport);
            const url = `${getApiUrl(endpoint)}?format=csv&start_date=${startDate}&end_date=${endDate}`;
            
            const response = await fetch(url, {
                credentials: 'include'
            });
            
            if (!response.ok) throw new Error('Failed to download CSV');
            
            const blob = await response.blob();
            const downloadUrl = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = downloadUrl;
            a.download = `funnel_report_${selectedReport}_${startDate}_${endDate}.csv`;
            document.body.appendChild(a);
            a.click();
            a.remove();
            window.URL.revokeObjectURL(downloadUrl);
        } catch (error) {
            console.error('Error downloading CSV:', error);
            alert('Failed to download CSV report');
        } finally {
            setLoading(false);
        }
    };

    const downloadPDF = async () => {
        if (!selectedReport || !startDate || !endDate) return;
        
        setLoading(true);
        try {
            const endpoint = getApiEndpoint(selectedReport);
            const url = `${getApiUrl(endpoint)}?format=json&start_date=${startDate}&end_date=${endDate}`;
            
            const response = await fetch(url, {
                credentials: 'include'
            });
            
            if (!response.ok) throw new Error('Failed to fetch data');
            
            const data = await response.json();
            
            // Generate PDF using jsPDF
            const doc = new jsPDF('l', 'mm', 'a4');
            const pageWidth = doc.internal.pageSize.getWidth();
            
            // Title
            doc.setFontSize(18);
            doc.setFont('helvetica', 'bold');
            const reportTitle = reportTypes.find(r => r.id === selectedReport)?.title || 'Funnel Report';
            doc.text(reportTitle, pageWidth / 2, 15, { align: 'center' });
            
            // Date range
            doc.setFontSize(10);
            doc.setFont('helvetica', 'normal');
            doc.text(`Date Range: ${startDate} to ${endDate}`, pageWidth / 2, 22, { align: 'center' });
            
            // Generate table based on report type
            if (selectedReport === 'overall-detailed') {
                const tableData = data.candidates.map(c => [
                    c.candidate_id,
                    c.candidate_name,
                    c.email,
                    c.job_title || 'N/A',
                    c.status || 'N/A',
                    c.invited ? '✓' : '✗',
                    c.accepted ? '✓' : '✗',
                    c.interviewed ? '✓' : '✗',
                    c.joined ? '✓' : '✗'
                ]);
                
                autoTable(doc, {
                    startY: 30,
                    head: [['ID', 'Name', 'Email', 'Job', 'Status', 'Invited', 'Accepted', 'Interviewed', 'Joined']],
                    body: tableData,
                    theme: 'grid',
                    styles: { fontSize: 8 }
                });
            } else if (selectedReport === 'overall-summary') {
                const tableData = [[
                    data.total_candidates,
                    data.invited,
                    data.accepted,
                    data.shortlisted,
                    data.interviewed,
                    data.joined,
                    `${data.acceptance_rate}%`,
                    `${data.join_rate}%`
                ]];
                
                autoTable(doc, {
                    startY: 30,
                    head: [['Total', 'Invited', 'Accepted', 'Shortlisted', 'Interviewed', 'Joined', 'Accept Rate', 'Join Rate']],
                    body: tableData,
                    theme: 'grid',
                    styles: { fontSize: 10 }
                });
            } else if (selectedReport === 'recruiter-detailed') {
                const tableData = [];
                data.recruiters.forEach(recruiter => {
                    recruiter.candidates.forEach(c => {
                        tableData.push([
                            recruiter.recruiter_name,
                            recruiter.recruiter_role,
                            c.candidate_name,
                            c.email,
                            c.job_title || 'N/A',
                            c.invited ? '✓' : '✗',
                            c.interviewed ? '✓' : '✗',
                            c.joined ? '✓' : '✗'
                        ]);
                    });
                });
                
                autoTable(doc, {
                    startY: 30,
                    head: [['Recruiter', 'Role', 'Candidate', 'Email', 'Job', 'Invited', 'Interviewed', 'Joined']],
                    body: tableData,
                    theme: 'grid',
                    styles: { fontSize: 7 }
                });
            } else if (selectedReport === 'recruiter-summary') {
                const tableData = data.recruiters.map(r => [
                    r.recruiter_name,
                    r.recruiter_role_name,
                    r.total_candidates,
                    r.invited,
                    r.accepted,
                    r.interviewed,
                    r.joined,
                    `${r.acceptance_rate}%`,
                    `${r.join_rate}%`
                ]);
                
                autoTable(doc, {
                    startY: 30,
                    head: [['Recruiter', 'Role', 'Total', 'Invited', 'Accepted', 'Interviewed', 'Joined', 'Accept Rate', 'Join Rate']],
                    body: tableData,
                    theme: 'grid',
                    styles: { fontSize: 8 }
                });
            }
            
            // Save PDF
            doc.save(`funnel_report_${selectedReport}_${startDate}_${endDate}.pdf`);
        } catch (error) {
            console.error('Error generating PDF:', error);
            alert('Failed to generate PDF report');
        } finally {
            setLoading(false);
        }
    };

    if (!isOpen) return null;

    return (
        <div className="modal-overlay" onClick={onClose}>
            <div className="funnel-modal" onClick={(e) => e.stopPropagation()}>
                <div className="modal-header">
                    <h2>Funnel Reports</h2>
                    <button className="close-btn" onClick={onClose}>
                        <X size={24} />
                    </button>
                </div>

                <div className="modal-body">
                    {!selectedReport ? (
                        <div className="report-types-grid">
                            {reportTypes.map((report) => (
                                <div
                                    key={report.id}
                                    className="report-type-card"
                                    onClick={() => handleReportSelect(report.id)}
                                    style={{ borderColor: report.color }}
                                >
                                    <div className="report-icon" style={{ backgroundColor: `${report.color}20`, color: report.color }}>
                                        {report.icon}
                                    </div>
                                    <h3>{report.title}</h3>
                                    <p>{report.description}</p>
                                </div>
                            ))}
                        </div>
                    ) : (
                        <div className="date-selection">
                            <button className="back-btn" onClick={handleBack}>
                                ← Back to Reports
                            </button>
                            
                            <h3>{reportTypes.find(r => r.id === selectedReport)?.title}</h3>
                            
                            <div className="date-inputs">
                                <div className="date-field">
                                    <label>
                                        <Calendar size={16} />
                                        Start Date
                                    </label>
                                    <input
                                        type="date"
                                        value={startDate}
                                        onChange={(e) => setStartDate(e.target.value)}
                                    />
                                </div>
                                
                                <div className="date-field">
                                    <label>
                                        <Calendar size={16} />
                                        End Date
                                    </label>
                                    <input
                                        type="date"
                                        value={endDate}
                                        onChange={(e) => setEndDate(e.target.value)}
                                    />
                                </div>
                            </div>
                            
                            <div className="download-buttons">
                                <button
                                    className="btn-download csv"
                                    onClick={downloadCSV}
                                    disabled={loading || !startDate || !endDate}
                                >
                                    <Download size={18} />
                                    Download CSV
                                </button>
                                
                                <button
                                    className="btn-download pdf"
                                    onClick={downloadPDF}
                                    disabled={loading || !startDate || !endDate}
                                >
                                    <Download size={18} />
                                    Download PDF
                                </button>
                            </div>
                            
                            {loading && <div className="loading-spinner">Generating report...</div>}
                        </div>
                    )}
                </div>
            </div>
        </div>
    );
};

export default FunnelReportsModal;
