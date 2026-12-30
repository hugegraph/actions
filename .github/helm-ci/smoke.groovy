// Licensed to the Apache Software Foundation (ASF) under one or more
// contributor license agreements. See the NOTICE file distributed with
// this work for additional information regarding copyright ownership.
// The ASF licenses this file to You under the Apache License, Version 2.0
// (the "License"); you may not use this file except in compliance with
// the License. You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.

// Each section is a separate HTTP transaction with the same bindings.
// Only the schema setup runs in the retryable Helm hook.
def label = 'helm_ci_smoke_v2'
def edgeLabel = 'helm_ci_link_v2'
def textKey = 'helm_ci_value_v2'
def numberKey = 'helm_ci_number_v2'
def run = '__HELM_CI_RUN__'
def a = run + '-a'
def b = run + '-b'
def rolledBack = run + '-rollback'

// phase: setup
def schema = graph.schema()
schema.propertyKey(textKey).asText().ifNotExist().create()
schema.propertyKey(numberKey).asInt().ifNotExist().create()
schema.vertexLabel(label).useCustomizeStringId().properties(textKey, numberKey).ifNotExist().create()
schema.edgeLabel(edgeLabel).sourceLabel(label).targetLabel(label).properties(numberKey).ifNotExist().create()
schema.indexLabel('helm_ci_value_idx_v2').onV(label).secondary().by(textKey).ifNotExist().create()
schema.checkAttachedIndexesReady()
'helm-ci setup passed'

// phase: create
g.addV(label).property(T.id, a).property(textKey, run + '-__PAIR__-a').property(numberKey, 11).iterate()
g.addV(label).property(T.id, b).property(textKey, run + '-__PAIR__-b').property(numberKey, 22).iterate()
g.V(a).addE(edgeLabel).to(g.V(b).next()).property(numberKey, 33).iterate()
'helm-ci create passed'

// phase: update
g.V(a).property(textKey, run + '-updated-a').property(numberKey, 12).iterate()
g.V(a).outE(edgeLabel).property(numberKey, 34).iterate()
'helm-ci update passed'

// phase: rollback
g.addV(label).property(T.id, rolledBack).property(textKey, run + '-rollback').property(numberKey, 99).iterate()
g.V(a).property(numberKey, 99).iterate()
g.V(a).outE(edgeLabel).property(numberKey, 99).iterate()
assert false : 'helm-ci-rollback'

// phase: delete-edge
g.V(a).outE(edgeLabel).drop().iterate()
'helm-ci delete-edge passed'

// phase: cleanup
g.V(a, b, rolledBack).drop().iterate()
'helm-ci cleanup passed'

// phase: verify
[[first:g.V(a).hasLabel(label).values(textKey).toList(),
  second:g.V(b).hasLabel(label).values(textKey).toList(),
  firstNumber:g.V(a).values(numberKey).toList(),
  secondNumber:g.V(b).values(numberKey).toList(),
  outgoing:g.V(a).out(edgeLabel).id().toList(),
  incomingEdges:g.V(b).inE(edgeLabel).count().next(),
  incoming:g.V(b).in(edgeLabel).id().toList(),
  weights:g.V(a).outE(edgeLabel).values(numberKey).toList(),
  edgeIds:g.V(a).outE(edgeLabel).id().toList(),
  vertices:g.V(a,b,rolledBack).count().next(),
  createdA:g.V().hasLabel(label).has(textKey,run + '-created-a').id().toList(),
  createdB:g.V().hasLabel(label).has(textKey,run + '-created-b').id().toList(),
  updatedA:g.V().hasLabel(label).has(textKey,run + '-updated-a').id().toList(),
  sentinelA:g.V().hasLabel(label).has(textKey,run + '-sentinel-a').id().toList(),
  sentinelB:g.V().hasLabel(label).has(textKey,run + '-sentinel-b').id().toList(),
  rollback:g.V().hasLabel(label).has(textKey,run + '-rollback').id().toList()]]
