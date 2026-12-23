from decimal import Decimal
from updates import update_tables
from places import geocode
from emails import compose_contact, compose_profile, compose_enquiry
from mail import sendmail
from summarise import buildersummary
import boto3
import simplejson as json
from boto3.dynamodb.conditions import Key, Attr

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
    if val.startswith('['):
        return json.loads(val)
    try:
        return int(val)
    except:
        return val

def queryOrScan(ddb_table, attr_values, fields, index=None):
    kw = {}
    postfilter = False
    if index:
        lsi = [i for i in ddb_table.local_secondary_indexes if i['IndexName'] == index]
        if len(lsi) == 0:
            raise Exception('bad index')
        kw['IndexName'] = index
        ks = lsi[0]['KeySchema']
    else:
        ks = ddb_table.key_schema
    pk = [i['AttributeName'] for i in ks if i['KeyType'] == 'HASH'][0]
    sk = None
    skl = [i['AttributeName'] for i in ks if i['KeyType'] == 'RANGE']
    if len(skl) == 1:
        sk = skl[0]
    if len(fields) > 0:
        if ' ' in ''.join(fields):
            postfilter = True
        else:
            kw['ProjectionExpression'] = ', '.join(fields)
    if sk is not None and sk in attr_values:
        pkv = attr_values[pk]
        if type(pkv) == list:
            if len(pkv) == 1:
                pkv = pkv[0]
            else:
                pkv = None
        skv = attr_values[sk]
        if type(skv) == list:
            if len(skv) == 1:
                skv = skv[0]
            else:
                skv = None
        if pkv is not None and skv is not None:
            kw['KeyConditionExpression'] = Key(pk).eq(pkv) & Key(sk).eq(skv)
    elif pk in attr_values:
        pkv = attr_values[pk]
        if type(pkv) == list:
            if len(pkv) == 1:
                pkv = pkv[0]
            else:
                pkv = None
        if pkv is not None:
            kw['KeyConditionExpression'] = Key(pk).eq(pkv)
    if 'KeyConditionExpression' in kw:
        data = ddb_table.query(**kw)
        total = data['ScannedCount']
        items = data['Items']
        if postfilter:
            items = [{k: v for k, v in item.items() if k in fields} for item in items]
        return items, total
    if len(attr_values) == 0:
        pass
    elif len(attr_values) == 1:
        attr, values = list(attr_values.items())[0]
        if type(values) != list:
            values = [values]
        kw['FilterExpression'] = Attr(attr).is_in(values)
    else:
        kw['FilterExpression'] = Attr(list(attr_values.keys())[0]).eq(list(attr_values.values())[0])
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

def mapf(item):
    item['id'] = int(item['ID'])
    del item['ID']
    item['membership'] = int(item['membership'])
    return item

def getMembers(p, fields):
    ddb_table = dynamodb.Table('member_members')
    if 'member' not in p:
        return {
            'statusCode': 400,
            'body': json.dumps("missing member parameter")
        }
    if 'id' in fields:
        fields = [f for f in fields if f != 'id']
        fields.append('ID')
    members = p['member']
    if type(members) != 'list':
        members = [members]
    items, total = queryOrScan(ddb_table, {'membership': members}, fields, index='member-id-index')
    items = [mapf(item) for item in items]
    return {
        'statusCode': 200,
        'body': json.dumps({ 'Items': items, 'Count': len(items), 'ScannedCount': total})
    }

def getIsMember(p):
    ddb_table = dynamodb.Table('member_members')
    if 'email' not in p:
        return {
            'statusCode': 400,
            'body': json.dumps("missing email parameter")
        }
    items, total = queryOrScan(ddb_table, {}, [])
    records = [item for item in items if item['email'] == p['email']]
    if len(records) == 0:
        return {
            'statusCode': 200,
            'body': json.dumps({"email": p['email'], "member": False})
        }
    record = records[0]
    isMember = record['status'] not in ['Deceased', 'Left OGA']
    if isMember:
        try:
            record['Has Login'] = True # trigger auth0 update
            ddb_table.put_item(Item=record)
        except Exception as e:
            print(f"[ERROR] Could not update member record for {record['email']}: {e}")
    return {
        'statusCode': 200,
        'body': json.dumps({"email": record['email'], "member": isMember})
    }

def gets(scope, table, qsp):
    try:
        fields = []
        if qsp is None:
            p = {}
        else:
            p = {}
            for k, v in qsp.items():
                if k == 'fields':
                    f = v.strip()
                    if ','  in f:
                        fields = [x.strip() for x in f.split(',')]
                    else:
                        fields = [f]
                else:
                    p[k] = paramMap(v)        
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
        items, total = queryOrScan(dynamodb.Table('member_members'), {'membership': [body['member']]}, ['ID','firstname','email'], index='membership')
        if total == 0:
            return {
                'statusCode': 400,
                'body': json.dumps("bad input")
            }
        id = body.get('id', None)
        if id is None:
            return {
                'statusCode': 400,
                'body': json.dumps("no member id provided")
            }
        member = [item for item in items if item.get('ID') == id]
        if len(member) == 1:
            ct = member[0]
            ct['id'] = ct['ID']
            del ct['ID']
            return sendmail(compose_contact(body, ct))
        return {
            'statusCode': 404,
            'body': json.dumps("no such member")
        }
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
