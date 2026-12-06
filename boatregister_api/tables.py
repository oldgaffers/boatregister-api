from decimal import Decimal
from updates import update_tables
from places import geocode
from emails import compose_contact, compose_profile, compose_enquiry
from mail import sendmail
from summarise import buildersummary
import boto3
import simplejson as json
from boto3.dynamodb.conditions import Key, Attr
#!!
dynamodb = boto3.resource('dynamodb')

def enquiry(body):
    sns = boto3.client('sns')
    sns.publish(
        TopicArn='arn:aws:sns:eu-west-1:651845762820:boatenquiry',
        Message=json.dumps(body),
        Subject=body['boat_name']
    )
    # print('sent message')
    return {
        'statusCode': 200,
        'body': json.dumps("Ok")
    }

def map_values(d):
    r = {}
    for k in d.keys():
        val = d[k]
        if isinstance(val, Decimal):
            val = int(val)
        r[k] = val
    return r

def putChangedFields(scope, table, body):
    ddb_table = dynamodb.Table(f"{scope}_{table}")
    data = json.loads(json.dumps(body), parse_float=Decimal)
    if 'key' in body:
        r = ddb_table.get_item(Key=body['key'])
        if 'Item' in r:
            existing = r['Item']
            data = {**existing, **body}
        else:
            print('no existing data for', body['key'])
        del data['key']
    data = map_values(data)
    ddb_table.put_item(Item=data)

def paramMap(val):
    if val == 'true':
        return True
    if val == 'false':
        return False
    try:
        return int(val)
    except:
        return val

def queryOrScan(ddb_table, attr_values, fields, index=None):
    kw = {}
    postfilter = False
    if len(fields) > 0:
        if ' ' in ''.join(fields):
            postfilter = True
        else:
            kw['ProjectionExpression'] = ', '.join(fields)
    if len(attr_values) == 0:
      return [], 0
    if len(attr_values) == 1:
        attr, values = list(attr_values.items())[0]
        if len(values) == 1:
            kw['KeyConditionExpression'] = Key(attr).eq(values[0])
            if index:
                kw['IndexName'] = index
            data = ddb_table.query(**kw)
            print('queryOrScan query', kw, data)
            total = data['ScannedCount']
            items = data['Items']
            if postfilter:
                items = [{k: v for k, v in item.items() if k in fields} for item in items]
            return items, total
    if len(attr_values) == 1:
        attr, values = list(attr_values.items())[0]
        kw['FilterExpression'] = Attr(attr).is_in(values)
    else:
        kw['FilterExpression'] = Attr(list(attr_values.keys())[0]).eq(paramMap(list(attr_values.values())[0]))
    data = ddb_table.scan(**kw)
    items = data['Items']
    total = data['ScannedCount']
    while'LastEvaluatedKey' in data:
        kw['ExclusiveStartKey'] = data['LastEvaluatedKey']
        data = ddb_table.scan(**kw)
        items.extend(data['Items'])
        total += data['ScannedCount']
    if postfilter:
        items = [{k: v for k, v in item.items() if k in fields} for item in items]
    return items, total

def mapMemberField(k):
    keymap = {
        'Interest Areas': 'interests', 
        'Member Number': 'membership',
        'Payment Method': 'payment', 
        'Trailer': 'smallboats',
        'GDPR': 'GDPR',
    }
    if k in keymap:
        k = keymap[k]
    else:
        k = k.lower().replace(' ', '_')
    return k

def mapMemberFields(item):
    return {mapMemberField(k): v for k, v in item.items()}

def reverseMapMemberField(k):
    keymap = {
        'interests': 'Interest Areas', 
        'membership': 'Member Number',
        'payment': 'Payment Method', 
        'smallboats': 'Trailer',
        'GDPR': 'GDPR',
        'id': 'ID',
    }
    if k in keymap:
        k = keymap[k]
    else:
        k = k.title().replace('_', ' ')
    return k

def reverseMapMemberFieldNames(fields):
    return [reverseMapMemberField(k) for k in fields]

def getMembers(p, fields):
    ddb_table = dynamodb.Table('members_raw')
    if 'member' not in p:
        return {
            'statusCode': 400,
            'body': json.dumps("missing member parameter")
        }
    members = [int(n) for n in p['member'].split(',')]
    items, total = queryOrScan(ddb_table, {'Member Number': members}, reverseMapMemberFieldNames(fields), index='membership')

    # Apply field mapping to each item
    items = [mapMemberFields(item) for item in items]

    return {
        'statusCode': 200,
        'body': json.dumps({ 'Items': items, 'Count': len(items), 'ScannedCount': total})
    }

def getIsMember(p):
    ddb_table = dynamodb.Table('members_raw')
    if 'email' not in p:
        return {
            'statusCode': 400,
            'body': json.dumps("missing email parameter")
        }
    items, total = queryOrScan(ddb_table, {}, [])
    records = [item for item in items if item['Email'] == p['email']]
    if len(records) == 0:
        return {
            'statusCode': 200,
            'body': json.dumps({"email": p['email'], "member": False})
        }
    record = records[0]
    isMember = record['Status'] not in ['Deceased', 'Left OGA']
    if isMember:
        try:
            record['Has Login'] = True # trigger auth0 update
            ddb_table.put_item(Item=record)
        except Exception as e:
            print(f"[ERROR] Could not update member record for {record['Email']}: {e}")
    return {
        'statusCode': 200,
        'body': json.dumps({"email": record['Email'], "member": isMember})
    }

def gets(scope, table, qsp):
    try:
        fields = []
        if qsp is None:
            p = {}
        else:
            p = qsp
            if 'fields' in p:
                f = p.pop('fields').strip()
                if ','  in f:
                    fields = [x.strip() for x in f.split(',')]
                else:
                    fields = [f]        
        if table == 'place':
            return geocode(dynamodb, qsp) 
        ddb_table = dynamodb.Table(f"{scope}_{table}")
        if table == 'builder':
            return buildersummary(ddb_table, qsp)
        if scope == 'member' and table == 'members':
            return getMembers(p, fields)
        if scope == 'public' and table == 'members':
            return getIsMember(p)
        items, total = queryOrScan(ddb_table, p, fields)
        return {
            'statusCode': 200,
            'body': json.dumps({ 'Items': items, 'Count': len(items), 'ScannedCount': total})
        }
    except Exception as e:
        print(f"[ERROR] Could not get from {scope} {table}: {e} with query {qsp}")
        return {
            'statusCode': 404,
            'body': json.dumps("that doesn't seem to be here")
        }

def puts(scope, table, body):
    if table in ['', 'contact', 'enquiry']:
        return {
            'statusCode': 404,
            'body': json.dumps("that doesn't seem to be here")
        }
    ddb_table = dynamodb.Table(f"{scope}_{table}")
    try:
        response = ddb_table.put_item(Item=body)
        if 'email' in body:
            sendmail(compose_enquiry(body))
        return {
            'statusCode': response['ResponseMetadata']['HTTPStatusCode'],
            'body': json.dumps('')
        }
    except:
        return {
            'statusCode': 404,
            'body': json.dumps("that doesn't seem to be here")
        }

def posts(scope, table, body):
    if table == 'update':
        update_tables(dynamodb, body)
        return {
            'statusCode': 200,
            'body': json.dumps("triggered update from boatregister")
        }
    if table == 'contact':
        if 'member' not in body:
            return {
                'statusCode': 400,
                'body': json.dumps("bad input")
            }
        items, total = queryOrScan(dynamodb.Table('members_raw'), {'Member Number': [body['member']]}, ['id','firstname','email'], index='membership')
        if total == 0:
            return {
                'statusCode': 400,
                'body': json.dumps("bad input")
            }
        id = body.get('id', None)
        member = [item for item in items if item['id'] == id]
        return sendmail(compose_contact(body, member[0]))
    if table == 'enquiry':
        return enquiry(body)
    if table == 'profile':
        return sendmail(compose_profile(body))
    if 'to' in body or 'cc' in body or 'bcc' in body:
        return sendmail(body)
    if table != '':
        putChangedFields(scope, table, body)
    return {
        'statusCode': 200,
        'body': json.dumps("put data to table")
    }
