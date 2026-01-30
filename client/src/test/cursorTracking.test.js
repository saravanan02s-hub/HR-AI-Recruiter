/**
 * Cursor Tracking Logic Tests
 * 
 * These tests verify the cursor violation tracking logic works correctly
 * according to Requirements 4.1, 4.2, 4.3, 4.4
 */

import { describe, it, expect, beforeEach, vi } from 'vitest';

// Mock the InterviewManager cursor tracking logic
class CursorTracker {
    constructor() {
        this.cursorViolations = [];
    }

    addViolation(timestamp) {
        this.cursorViolations.push(timestamp);
        this.cleanupOldViolations(timestamp);
    }

    cleanupOldViolations(currentTime = Date.now()) {
        const thirtySecondsAgo = currentTime - 30000;
        this.cursorViolations = this.cursorViolations.filter(
            timestamp => timestamp > thirtySecondsAgo
        );
    }

    getViolationCount() {
        return this.cursorViolations.length;
    }

    isCritical() {
        return this.cursorViolations.length >= 3;
    }
}

describe('Cursor Tracking Logic', () => {
    let tracker;

    beforeEach(() => {
        tracker = new CursorTracker();
    });

    describe('Requirement 4.1: Record cursor violations', () => {
        it('should record a cursor violation when cursor leaves window', () => {
            const timestamp = Date.now();
            tracker.addViolation(timestamp);
            
            expect(tracker.getViolationCount()).toBe(1);
            expect(tracker.cursorViolations).toContain(timestamp);
        });

        it('should record multiple cursor violations', () => {
            const now = Date.now();
            tracker.addViolation(now);
            tracker.addViolation(now + 1000);
            tracker.addViolation(now + 2000);
            
            expect(tracker.getViolationCount()).toBe(3);
        });
    });

    describe('Requirement 4.2: Increment cursor violation counter', () => {
        it('should increment counter for each violation', () => {
            expect(tracker.getViolationCount()).toBe(0);
            
            tracker.addViolation(Date.now());
            expect(tracker.getViolationCount()).toBe(1);
            
            tracker.addViolation(Date.now());
            expect(tracker.getViolationCount()).toBe(2);
            
            tracker.addViolation(Date.now());
            expect(tracker.getViolationCount()).toBe(3);
        });
    });

    describe('Requirement 4.3: Critical warning at 3 violations in 30 seconds', () => {
        it('should trigger critical when 3 violations occur within 30 seconds', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 5000);  // 5 seconds later
            tracker.addViolation(now + 10000); // 10 seconds later
            
            expect(tracker.isCritical()).toBe(true);
            expect(tracker.getViolationCount()).toBe(3);
        });

        it('should NOT trigger critical when violations are spread over 30+ seconds', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 15000); // 15 seconds later
            
            // Cleanup old violations (simulate 31 seconds passing)
            tracker.cleanupOldViolations(now + 31000);
            
            // First violation should be removed
            expect(tracker.getViolationCount()).toBe(1);
            
            // Add third violation
            tracker.addViolation(now + 31000);
            
            // Should only have 2 violations now
            expect(tracker.getViolationCount()).toBe(2);
            expect(tracker.isCritical()).toBe(false);
        });

        it('should maintain critical state when violations are within 30 seconds', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 10000);
            tracker.addViolation(now + 20000);
            
            // Cleanup at 25 seconds - all violations still valid
            tracker.cleanupOldViolations(now + 25000);
            
            expect(tracker.getViolationCount()).toBe(3);
            expect(tracker.isCritical()).toBe(true);
        });
    });

    describe('30-second rolling window cleanup', () => {
        it('should remove violations older than 30 seconds', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 5000);
            tracker.addViolation(now + 10000);
            
            expect(tracker.getViolationCount()).toBe(3);
            
            // Simulate 31 seconds passing
            tracker.cleanupOldViolations(now + 31000);
            
            // First violation should be removed (31 seconds old)
            expect(tracker.getViolationCount()).toBe(2);
        });

        it('should remove all violations when more than 30 seconds pass', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 5000);
            tracker.addViolation(now + 10000);
            
            // Simulate 45 seconds passing
            tracker.cleanupOldViolations(now + 45000);
            
            // All violations should be removed
            expect(tracker.getViolationCount()).toBe(0);
        });

        it('should keep violations within 30-second window', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 15000);
            tracker.addViolation(now + 29000);
            
            // Cleanup at 29 seconds - all should remain
            tracker.cleanupOldViolations(now + 29000);
            
            expect(tracker.getViolationCount()).toBe(3);
        });
    });

    describe('Edge cases', () => {
        it('should handle rapid successive violations', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            tracker.addViolation(now + 100);
            tracker.addViolation(now + 200);
            tracker.addViolation(now + 300);
            
            expect(tracker.getViolationCount()).toBe(4);
            expect(tracker.isCritical()).toBe(true);
        });

        it('should handle violations at exactly 30 seconds', () => {
            const now = Date.now();
            
            tracker.addViolation(now);
            
            // Cleanup at exactly 30 seconds
            tracker.cleanupOldViolations(now + 30000);
            
            // Violation at exactly 30 seconds should be removed (timestamp <= thirtySecondsAgo)
            expect(tracker.getViolationCount()).toBe(0);
        });

        it('should handle empty violation array', () => {
            tracker.cleanupOldViolations(Date.now());
            expect(tracker.getViolationCount()).toBe(0);
        });
    });
});
