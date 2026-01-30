#!/usr/bin/env python3
"""
CLI Tool to view Gemini API token usage
Usage: python view_token_usage.py [options]
"""

import json
import argparse
from datetime import datetime
from token_tracker import get_tracker


def format_cost(cost):
    """Format cost with proper precision"""
    return f"${cost:.6f}"


def format_number(num):
    """Format number with thousands separator"""
    return f"{num:,}"


def print_session_stats():
    """Print current session statistics"""
    tracker = get_tracker()
    stats = tracker.get_session_stats()
    
    print("\n" + "="*60)
    print("📊 CURRENT SESSION STATISTICS")
    print("="*60)
    print(f"Session Start: {stats['session_start']}")
    print(f"Total API Calls: {format_number(stats['api_calls'])}")
    print(f"\nGemini API Token Usage:")
    print(f"  Input Tokens:  {format_number(stats['input_tokens'])}")
    print(f"  Output Tokens: {format_number(stats['output_tokens'])}")
    print(f"  Total Tokens:  {format_number(stats['total_tokens'])}")
    print(f"\nText-to-Speech Usage:")
    print(f"  TTS Requests:  {format_number(stats.get('tts_requests', 0))}")
    print(f"  TTS Characters: {format_number(stats.get('tts_characters', 0))}")
    print(f"\nCost Breakdown:")
    print(f"  Input Cost:  {format_cost(stats['cost']['input'])}")
    print(f"  Output Cost: {format_cost(stats['cost']['output'])}")
    print(f"  TTS Cost:    {format_cost(stats['cost'].get('tts', 0))}")
    print(f"  Total Cost:  {format_cost(stats['cost']['total'])}")
    print("="*60 + "\n")


def print_operation_stats():
    """Print statistics by operation"""
    tracker = get_tracker()
    stats = tracker.get_usage_by_operation()
    
    if not stats:
        print("\n⚠️  No operations recorded yet\n")
        return
    
    print("\n" + "="*80)
    print("📈 USAGE BY OPERATION")
    print("="*80)
    print(f"{'Operation':<25} {'Calls':<8} {'Input':<12} {'Output':<12} {'Total':<12} {'Cost':<12}")
    print("-"*80)
    
    for operation, data in sorted(stats.items()):
        print(f"{operation:<25} {data['calls']:<8} "
              f"{format_number(data['input_tokens']):<12} "
              f"{format_number(data['output_tokens']):<12} "
              f"{format_number(data['total_tokens']):<12} "
              f"{format_cost(data['total_cost']):<12}")
    
    print("="*80 + "\n")


def print_recent_logs(limit=10):
    """Print recent token usage logs"""
    tracker = get_tracker()
    logs = tracker.get_recent_logs(limit)
    
    if not logs:
        print("\n⚠️  No recent logs found\n")
        return
    
    print("\n" + "="*80)
    print(f"📝 RECENT ACTIVITY (Last {limit})")
    print("="*80)
    
    for log in logs:
        timestamp = datetime.fromisoformat(log['timestamp']).strftime('%Y-%m-%d %H:%M:%S')
        print(f"\n[{timestamp}] {log['operation']}")
        print(f"  Tokens: In={format_number(log['tokens']['input'])} | "
              f"Out={format_number(log['tokens']['output'])} | "
              f"Total={format_number(log['tokens']['total'])}")
        print(f"  Cost: {format_cost(log['cost']['total'])}")
        
        if log.get('metadata'):
            metadata_str = " | ".join([f"{k}={v}" for k, v in log['metadata'].items()])
            print(f"  Metadata: {metadata_str}")
    
    print("\n" + "="*80 + "\n")


def print_interview_stats(interview_id):
    """Print token usage for a specific interview"""
    tracker = get_tracker()
    stats = tracker.get_usage_by_interview(interview_id)
    
    if stats['total_tokens'] == 0:
        print(f"\n⚠️  No token usage found for interview {interview_id}\n")
        return
    
    print("\n" + "="*60)
    print(f"🎯 TOKEN USAGE FOR INTERVIEW {interview_id}")
    print("="*60)
    print(f"Total Input Tokens:  {format_number(stats['total_input_tokens'])}")
    print(f"Total Output Tokens: {format_number(stats['total_output_tokens'])}")
    print(f"Total Tokens:        {format_number(stats['total_tokens'])}")
    print(f"Total Cost:          {format_cost(stats['total_cost'])}")
    
    if stats['operations']:
        print(f"\nOperations ({len(stats['operations'])}):")
        for op in stats['operations']:
            timestamp = datetime.fromisoformat(op['timestamp']).strftime('%H:%M:%S')
            print(f"  [{timestamp}] {op['operation']}: "
                  f"{format_number(op['tokens']['total'])} tokens "
                  f"({format_cost(op['cost']['total'])})")
    
    print("="*60 + "\n")


def main():
    parser = argparse.ArgumentParser(
        description='View Gemini API token usage statistics',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python view_token_usage.py                    # Show session stats
  python view_token_usage.py --all              # Show all statistics
  python view_token_usage.py --operations       # Show operation breakdown
  python view_token_usage.py --recent 20        # Show last 20 logs
  python view_token_usage.py --interview 123    # Show stats for interview 123
        """
    )
    
    parser.add_argument('--all', action='store_true',
                        help='Show all statistics')
    parser.add_argument('--operations', action='store_true',
                        help='Show usage by operation')
    parser.add_argument('--recent', type=int, metavar='N',
                        help='Show N recent logs')
    parser.add_argument('--interview', type=int, metavar='ID',
                        help='Show usage for specific interview ID')
    
    args = parser.parse_args()
    
    # If no arguments, show session stats
    if not any([args.all, args.operations, args.recent, args.interview]):
        print_session_stats()
        return
    
    # Show requested statistics
    if args.all:
        print_session_stats()
        print_operation_stats()
        print_recent_logs(10)
    else:
        if args.operations or args.all:
            print_operation_stats()
        
        if args.recent:
            print_recent_logs(args.recent)
        
        if args.interview:
            print_interview_stats(args.interview)
        
        # Always show session stats if specific options are used
        if not args.interview:
            print_session_stats()


if __name__ == "__main__":
    main()
