// Export utility functions for candidate assessments
import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';

console.log('[Export Utils] jsPDF loaded:', typeof jsPDF);
console.log('[Export Utils] autoTable loaded:', typeof autoTable);

/* ======================================================
   CSV HELPERS — EXCEL SAFE (FIXED)
====================================================== */

const BOM = '\uFEFF'; // UTF-8 BOM for Excel

const csvEscape = (value) =>
  `"${String(value ?? '')
    .replace(/"/g, '""')
    .replace(/\r?\n/g, ' ')}"`;

/* ======================================================
   EXPORT SUMMARY CSV
====================================================== */

export const exportToCSV = (assessments, onProgress) => {
  return new Promise((resolve, reject) => {
    try {
      if (!assessments || assessments.length === 0) {
        reject(new Error('No assessments selected for export'));
        return;
      }

      const startTime = Date.now();
      const totalSteps = assessments.length + 2;
      let currentStep = 0;

      const updateProgress = () => {
        currentStep++;
        const progress = Math.round((currentStep / totalSteps) * 100);
        const elapsed = (Date.now() - startTime) / 1000;
        const eta = Math.round((elapsed / currentStep) * (totalSteps - currentStep));
        if (onProgress) onProgress(progress, eta);
      };

      const headers = [
        'Assessment ID',
        'Candidate Name',
        'Email',
        'Phone',
        'Position',
        'Job Title',
        'Overall Score',
        'Max Score',
        'Score Percentage',
        'Status',
        'Good Performance',
        'Average Performance',
        'Below Average',
        'Total Warnings',
        'Suitability Score',
        'Assessment Date'
      ];

      updateProgress();

      const rows = assessments.map((assessment) => {
        updateProgress();
        return [
          assessment.id || '',
          assessment.candidate?.name || '',
          assessment.candidate?.email || '',
          assessment.candidate?.phone || '',
          assessment.candidate?.position || '',
          assessment.jobTitle || '',
          (assessment.overallScore || 0).toFixed(2),
          (assessment.maxScore || 5.0).toFixed(2),
          `${(assessment.overallScorePercent || 0).toFixed(1)}%`,
          assessment.status || '',
          assessment.metrics?.good || 0,
          assessment.metrics?.average || 0,
          assessment.metrics?.below || 0,
          assessment.metrics?.warnings || 0,
          (assessment.feedback?.suitabilityScore || assessment.overallScorePercent || 0).toFixed(1),
          assessment.createdAt ? new Date(assessment.createdAt).toLocaleString() : ''
        ];
      });

      const csvContent = [
        headers.map(csvEscape).join(','),
        ...rows.map((row) => row.map(csvEscape).join(','))
      ].join('\n');

      updateProgress();

      const blob = new Blob([BOM + csvContent], {
        type: 'text/csv;charset=utf-8'
      });

      const link = document.createElement('a');
      const url = URL.createObjectURL(blob);
      const filename = `candidate_assessments_${new Date().toISOString().split('T')[0]}.csv`;

      link.href = url;
      link.download = filename;
      link.style.visibility = 'hidden';

      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);

      resolve(filename);
    } catch (error) {
      reject(error);
    }
  });
};

/* ======================================================
   EXPORT DETAILED CSV
====================================================== */

export const exportDetailedToCSV = (assessments, onProgress) => {
  return new Promise((resolve, reject) => {
    try {
      if (!assessments || assessments.length === 0) {
        reject(new Error('No assessments selected for export'));
        return;
      }

      const startTime = Date.now();
      let totalRows = 1;
      assessments.forEach((a) => (totalRows += a.answers?.length || 1));
      let currentRow = 0;

      const updateProgress = () => {
        currentRow++;
        const progress = Math.round((currentRow / totalRows) * 100);
        const elapsed = (Date.now() - startTime) / 1000;
        const eta = Math.round((elapsed / currentRow) * (totalRows - currentRow));
        if (onProgress) onProgress(progress, eta);
      };

      const rows = [];

      rows.push([
        'Assessment ID',
        'Candidate Name',
        'Email',
        'Question Number',
        'Question Text',
        'Answer Transcript',
        'Score',
        'Max Score',
        'Score %',
        'AI Verdict'
      ]);
      updateProgress();

      assessments.forEach((assessment) => {
        const name = assessment.candidate?.name || 'Unknown';
        const email = assessment.candidate?.email || '';
        const id = assessment.id || '';

        if (assessment.answers?.length) {
          assessment.answers.forEach((answer, idx) => {
            const transcript = answer.transcriptSegments
              ? answer.transcriptSegments.map((s) => s.text).join(' ')
              : 'No transcript';

            rows.push([
              id,
              name,
              email,
              idx + 1,
              answer.question || '',
              transcript,
              (answer.score || 0).toFixed(2),
              5.0,
              `${(answer.scorePercent || 0).toFixed(1)}%`,
              answer.verdict || ''
            ]);
            updateProgress();
          });
        } else {
          rows.push([id, name, email, '', 'No answers recorded', '', '', '', '', '']);
          updateProgress();
        }
      });

      const csvContent = rows
        .map((row) => row.map(csvEscape).join(','))
        .join('\n');

      const blob = new Blob([BOM + csvContent], {
        type: 'text/csv;charset=utf-8'
      });

      const link = document.createElement('a');
      const url = URL.createObjectURL(blob);
      const filename = `detailed_assessments_${new Date().toISOString().split('T')[0]}.csv`;

      link.href = url;
      link.download = filename;
      link.style.visibility = 'hidden';

      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);

      resolve(filename);
    } catch (error) {
      reject(error);
    }
  });
};

/* ======================================================
   SINGLE ASSESSMENT PDF (UNCHANGED)
====================================================== */

export const exportToPDF = async (assessment, candidateName, onProgress) => {
  return new Promise((resolve, reject) => {
    try {
      const startTime = Date.now();
      const totalSteps = 8;
      let currentStep = 0;

      const updateProgress = () => {
        currentStep++;
        const progress = Math.round((currentStep / totalSteps) * 100);
        const elapsed = (Date.now() - startTime) / 1000;
        const eta = Math.round((elapsed / currentStep) * (totalSteps - currentStep));
        if (onProgress) onProgress(progress, eta);
      };

      const doc = new jsPDF('l', 'mm', 'a4');
      const pageWidth = doc.internal.pageSize.getWidth();
      const pageHeight = doc.internal.pageSize.getHeight();

      doc.setFontSize(18);
      doc.setTextColor(91, 111, 237);
      doc.text('Candidate Assessment Report', pageWidth / 2, 15, { align: 'center' });
      updateProgress();

      doc.setFontSize(12);
      doc.setTextColor(0, 0, 0);
      doc.text(`Candidate: ${assessment.candidate?.name || 'Unknown'}`, 14, 25);
      doc.setFontSize(10);
      doc.text(`Email: ${assessment.candidate?.email || 'N/A'}`, 14, 31);
      doc.text(`Position: ${assessment.candidate?.position || 'N/A'}`, 14, 36);
      doc.text(`Assessment ID: #${assessment.id}`, 14, 41);
      doc.text(`Date: ${new Date().toLocaleDateString()}`, pageWidth - 60, 25);
      updateProgress();

      const overallScore = assessment.overallScore || 0;
      const maxScore = assessment.maxScore || 5.0;
      const overallPercent = assessment.overallScorePercent || 0;

      doc.setFontSize(14);
      doc.setTextColor(16, 185, 129);
      doc.text(
        `Overall Score: ${overallScore.toFixed(1)}/${maxScore.toFixed(1)} (${overallPercent.toFixed(1)}%)`,
        pageWidth - 60,
        31
      );
      updateProgress();

      let yPos = 50;

      doc.setFontSize(12);
      doc.setTextColor(0, 0, 0);
      doc.text('Performance Metrics', 14, yPos);
      yPos += 5;

      const metrics = assessment.metrics || { good: 0, average: 0, below: 0, warnings: 0 };
      doc.autoTable({
        startY: yPos,
        head: [['Metric', 'Count']],
        body: [
          ['Good Performance (80-100%)', metrics.good],
          ['Average Performance (40-79%)', metrics.average],
          ['Below Average (0-40%)', metrics.below],
          ['Total Warnings', metrics.warnings]
        ],
        theme: 'grid',
        headStyles: { fillColor: [91, 111, 237], textColor: 255 },
        styles: { fontSize: 10 }
      });

      yPos = doc.lastAutoTable.finalY + 10;
      updateProgress();

      const feedbackText =
        assessment.feedback?.aiOverall || 'Assessment feedback not yet generated.';
      const splitFeedback = doc.splitTextToSize(feedbackText, pageWidth - 28);

      doc.text('Overall Feedback', 14, yPos);
      yPos += 5;
      doc.setFontSize(9);
      doc.text(splitFeedback, 14, yPos);
      updateProgress();

      const filename = `assessment_report_${candidateName.replace(/\s+/g, '_')}_${new Date()
        .toISOString()
        .split('T')[0]}.pdf`;
      doc.save(filename);
      updateProgress();

      resolve(filename);
    } catch (error) {
      reject(error);
    }
  });
};

/* ======================================================
   MULTIPLE ASSESSMENTS PDF (UNCHANGED)
====================================================== */

export const exportMultipleAssessmentsToPDF = (assessments, onProgress) => {
  return new Promise((resolve, reject) => {
    try {
      if (!assessments || assessments.length === 0) {
        reject(new Error('No assessments selected for export'));
        return;
      }

      const doc = new jsPDF('l', 'mm', 'a4');
      const pageWidth = doc.internal.pageSize.getWidth();

      doc.setFontSize(18);
      doc.setTextColor(91, 111, 237);
      doc.text('Candidate Assessments Report', pageWidth / 2, 15, { align: 'center' });

      doc.autoTable({
        startY: 30,
        head: [['ID', 'Candidate', 'Email', 'Job', 'Score', '%', 'Status']],
        body: assessments.map((a) => [
          `#${a.id}`,
          a.candidate?.name || '',
          a.candidate?.email || '',
          a.jobTitle || '',
          `${(a.overallScore || 0).toFixed(1)}/${(a.maxScore || 5).toFixed(1)}`,
          `${(a.overallScorePercent || 0).toFixed(1)}%`,
          a.status || ''
        ]),
        theme: 'grid',
        headStyles: { fillColor: [91, 111, 237], textColor: 255 },
        styles: { fontSize: 8 }
      });

      const filename = `assessments_summary_${new Date().toISOString().split('T')[0]}.pdf`;
      doc.save(filename);

      resolve(filename);
    } catch (error) {
      reject(error);
    }
  });
};
