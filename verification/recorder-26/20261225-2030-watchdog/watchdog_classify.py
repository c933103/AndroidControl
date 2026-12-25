"""Conservative evidence classifier for the synthetic recorder acceptance logs.

It separates platform watchdog paths from the final application exception.
No status is a passing media acceptance result.
"""
import re

_ALLOC = re.compile(r'allocate\((c2\.[^)]+)\)')
_CREATED = re.compile(r'Created component \[(c2\.[^\]]+)\]')
_WATCH_LIVE = re.compile(r'\[(c2\.[^\]]+)\] previous call to (\w+) exceeded timeout')
_WATCH_NULL = re.compile(r'previous call to (\w+) exceeded timeout and the component is already released')
_FATAL = re.compile(r'Codec reported err .*UNKNOWN_ERROR, actionCode 0, while in state (\d+)/(\w+)')
_RELEASED = re.compile(r'configure\(\) is valid only at Initialized state; currently at Released state')

def parse_source_log(log):
    events=[]
    for i,line in enumerate(log.splitlines()):
        for kind,pattern in [('allocate',_ALLOC),('created',_CREATED),
                             ('watch_live',_WATCH_LIVE),('watch_null',_WATCH_NULL),
                             ('fatal',_FATAL),('configure_released',_RELEASED)]:
            m=pattern.search(line)
            if m:
                events.append({'line':i+1,'kind':kind,'fields':list(m.groups())})
                break
        else:
            if 'read media type:' in line:
                events.append({'line':i+1,'kind':'media_type_read','fields':[]})
            elif 'query failed after returning' in line:
                events.append({'line':i+1,'kind':'query_returned','fields':[]})
    return events

def classify(log, report):
    if log is None or report is None:
        return {'classification':'media_not_observed','media_acceptance_assessed':False,'reasons':['missing codec log or report']}
    ev=parse_source_log(log); reasons=[]; matches=[]
    failure=str(report.get('failure',''))
    queued=(report.get('encoderFailure') or {}).get('queuedInputs')
    for j,event in enumerate(ev):
        kind=event['kind'];fields=event['fields']; before=ev[:j]; after=ev[j+1:]
        if kind not in ('watch_live','watch_null'):continue
        allocations=[a for a in before if a['kind']=='allocate']
        if not allocations:
            matches.append({'kind':'watchdog_unattributed_missing_allocate','line':event['line']});continue
        # A different later allocation is a boundary: do not attach its error
        # or creation receipt to the earlier watchdog.
        end=next((k for k,a in enumerate(after) if a['kind']=='allocate'),len(after));after=after[:end]
        a=allocations[-1]; component=a['fields'][0]
        within=[v for v in before if v['line']>=a['line']]
        created=any(v['kind']=='created' and v['fields'][0]==component for v in within)
        if kind=='watch_live' and fields[0]!=component:
            matches.append({'kind':'watchdog_unattributed_component_mismatch','line':event['line']});continue
        fatal=next((v for v in after if v['kind']=='fatal'),None)
        release=any(v['kind']=='configure_released' for v in after)
        if kind=='watch_live' and fields[1]=='allocate' and created and fatal and fatal['fields'][1]=='INITIALIZED' and release and 'currently at Released state' in failure and queued==0:
            pre=any(v['kind']=='media_type_read' for v in within)
            endquery=any(v['kind']=='query_returned' for v in after)
            matches.append({'kind':'allocation_watchdog_fatal_before_application_configure','component':component,'line':event['line'],'within_configuration_initialization':pre and endquery,'queued_inputs':queued})
        elif kind=='watch_null' and fields[0]=='allocate' and len(allocations)==1 and not created and any(v['kind']=='created' and v['fields'][0]==component for v in after) and not fatal:
            matches.append({'kind':'allocation_watchdog_null_component_then_created','component':component,'line':event['line'],'fatal_callback_observed':False})
        elif kind=='watch_live' and fields[1]=='start' and created and fatal and fatal['fields'][1]=='STARTING':
            matches.append({'kind':'start_watchdog_fatal','component':component,'line':event['line']})
        else:
            matches.append({'kind':'watchdog_unattributed_partial_sequence','line':event['line'],'operation':fields[-1]})
    if len(matches)==1:
        classification=matches[0]['kind']
    elif matches:
        classification='multiple_watchdog_events'
    else:
        classification='no_matching_watchdog_event_in_captured_log'
    return {'classification':classification,'media_acceptance_assessed':False,'matches':matches,
            'capture_events':ev,'actual_report_passed':report.get('passed'),'failure':failure.splitlines()[0] if failure else None}
