import json
import os
import boto3

def guest():
        bucket = os.environ.get('UPLOAD_BUCKET', None)
        pool = os.environ.get('ID_POOL', None)
        idpool = f'eu-west-1:{pool}'
        cognito = boto3.client('cognito-identity')
        response = cognito.get_id(IdentityPoolId=idpool)
        identityId = response['IdentityId']
        return {
            'statusCode': 200,
            'headers': { 'content-type': 'application/json'},
            'body': json.dumps({
                'bucketName': bucket,
                 'region': 'eu-west-1',
                 'identityId': identityId,
                 'identityPoolId': idpool,
            })
        }

def member(user):
        pool = os.environ.get('ID_POOL', None)
        idpool = f'eu-west-1:{pool}'
        cognito = boto3.client('cognito-identity')
        response = cognito.get_open_id_token_for_developer_identity(
            IdentityPoolId=idpool,
            Logins={'oga.org.uk': user}
        )
        return {
            'statusCode': 200,
            'headers': { 'content-type': 'application/json'},
            'body': json.dumps({
                 'region': 'eu-west-1',
                 'identityId': response['IdentityId'],
                 'identityPoolId': idpool,
                 'token': response['Token'],
            })
        }

def getCredentials(scope, id):
    # print('getCredentials', scope, id)
    if scope == 'public' or id is None:
        return guest()
    if scope == 'member':
        return member(f"gold:{id}")
    return {
        'statusCode': 404,
        'body': json.dumps("that doesn't seem to be here")
    }