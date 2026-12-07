import simplejson as json
from tables import gets, puts, posts
from credentials import getCredentials

def lambda_handler(event, context):
    # print(json.dumps(event))
    rq = event['requestContext']
    if 'authorizer' in rq:
        auth = rq['authorizer']
        if 'jwt' in auth:
            claims = auth['jwt']['claims']
        else:
            claims = auth['claims']
    else:
        claims = {'https://oga.org.uk/roles': '[]'}
    roles = claims['https://oga.org.uk/roles'][1:-1].split(' ')
    roles.append('public')
    id = claims.get('oga.org.uk/id', None)
    print('claims', claims)
    pp = event.get('pathParameters', {})
    scope = pp.get('scope', 'public')
    table = pp.get('table', '')    
    if scope in roles:
        # print('scope matches')
        pass
    else:
        return {
            'statusCode': 403,
            'body': json.dumps("user does not have permission to access this table")
        } 
    method = event.get('httpMethod', rq['http']['method'])
    qsp = event.get('queryStringParameters', {})
    if method == 'GET':
        if rq['http']['path'].endswith('upload_credentials'):
            return getCredentials('public', id)
        elif rq['http']['path'].endswith('/credentials'):
            return getCredentials('member', id)
        elif table == 'credentials':
            return getCredentials(scope, id)
        return gets(scope, table, qsp)
    elif method == 'PUT':
        return puts(scope, table, json.loads(event['body']))
    elif method == 'POST':
        return posts(scope, table, json.loads(event['body']))
    else:
        return {
            'statusCode': 200,
            'body': json.dumps("sorry, I didn't understand that")
        }
