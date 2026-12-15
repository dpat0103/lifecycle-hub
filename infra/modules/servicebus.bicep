// Service Bus namespace with the lifecycle-events topic and one subscription
// per consumer, so each consumer has its own retries and dead-letter queue
// (AGENTS.md Section 4). Settings match the local emulator's
// infra/local/servicebus-config.json, without its local-only smoke subscription.

param namespaceName string
param location string
param tags object

@description('Consumers of lifecycle events. Must match the subscription_name values in hub/function_app.py.')
param subscriptionNames string[] = [
  'app-provisioner'
  'audit-writer'
  'directory-sync'
]

// How long an unhandled event waits before it is dead-lettered. One hour is
// copied from the local emulator, which allows no more than that. Azure has no
// such limit, so here it is a real choice: if the hub is down or failing for
// longer than an hour, pending events move to the dead-letter queue (visible on
// the console's Dead letters page, and resendable) instead of waiting.
// TODO(owner): keep one hour, or allow longer in Azure (for example P1D)?
var messageTimeToLive = 'PT1H'

resource namespace 'Microsoft.ServiceBus/namespaces@2026-01-01' = {
  name: namespaceName
  location: location
  tags: tags
  // Standard is the lowest tier with topics.
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  properties: {
    // No SAS keys: senders and receivers need an Entra identity with a Service
    // Bus data role (ADR 0018).
    disableLocalAuth: true
    minimumTlsVersion: '1.2'
  }
}

resource topic 'Microsoft.ServiceBus/namespaces/topics@2026-01-01' = {
  parent: namespace
  name: 'lifecycle-events'
  properties: {
    defaultMessageTimeToLive: messageTimeToLive
    requiresDuplicateDetection: false
  }
}

resource subscriptions 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2026-01-01' = [
  for name in subscriptionNames: {
    parent: topic
    name: name
    properties: {
      // A message that is never handled within its time to live goes to the
      // dead-letter queue instead of disappearing, so failures stay visible.
      defaultMessageTimeToLive: messageTimeToLive
      deadLetteringOnMessageExpiration: true
      lockDuration: 'PT1M'
      // The provisioner's retry and dead-letter logic reads the delivery count
      // (SB_MAX_DELIVERY_COUNT in the hub defaults to the same 10).
      maxDeliveryCount: 10
      requiresSession: false
    }
  }
]

output namespaceName string = namespace.name
output namespaceId string = namespace.id
output fullyQualifiedNamespace string = '${namespace.name}.servicebus.windows.net'
output topicName string = topic.name
