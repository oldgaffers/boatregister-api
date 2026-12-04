import simplejson as json
from builders import fetch_boatbuilder_history

def buildersummary(builders, qsp, timestamp):
    if 'builder' not in qsp:
        return {
            'statusCode': 400,
            'body': json.dumps("missing builder parameter")
        }
    builder = qsp['builder']
    place = qsp.get('place')
    summary = fetch_boatbuilder_history(builders, builder, place)
    if not summary:
        return {
            'statusCode': 404,
            'body': json.dumps("that doesn't seem to be here")
        }
    return {
        'statusCode': 200,
        'body': json.dumps(summary)
    }