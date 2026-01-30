export function cleanTranscriptMultilingual(text = '') {
    if (!text) return '';

    return text
        // Remove long sequences of numbers (e.g., "1 2 3 4 5 6 7 8 9 10 11...")
        .replace(/(?:\b\d+\b\s*){5,}/g, '')
        
        // Remove algebra / math expressions (1.7 x ^ 6Y etc.)
        .replace(/\b[\d.]+\s*[xX^*/+=-]\s*[\dA-Za-z]+\b/g, '')
        
        // Remove repeated number patterns (e.g., "10 10 10 10 10")
        .replace(/\b(\d+)(?:\s+\1){3,}\b/g, '')

        // Remove standalone numbers (including decimals)
        .replace(/\b\d+\.?\d*\b/g, '')

        // Keep English + Indian language scripts only
        .replace(
            /[^a-zA-Z\s\u0900-\u097F\u0980-\u09FF\u0A00-\u0A7F\u0A80-\u0AFF\u0B80-\u0BFF\u0C00-\u0C7F\u0C80-\u0CFF\u0D00-\u0D7F\u0600-\u06FF]/g,
            ''
        )

        // Normalize spaces
        .replace(/\s+/g, ' ')
        .trim();
}

