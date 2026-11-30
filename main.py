#!/usr/bin/env python

import sys
import os.path
from enum import Enum
from os.path import join as PJ
from collections import OrderedDict
import re
import json
import numpy as np
from tqdm import tqdm
import igraph as ig
import jgf

def optional_number(value, name):
	if value is None or (isinstance(value, str) and value.strip().lower() in ("", "none")):
		return None
	try:
		number = float(value)
	except (ValueError, TypeError):
		raise ValueError(f"{name} must be a finite number or omitted") from None
	if not np.isfinite(number):
		raise ValueError(f"{name} must be a finite number or omitted")
	return number


configFilename = "config.json"
argCount = len(sys.argv)
if(argCount > 1):
		configFilename = sys.argv[1]

outputDirectory = "output"
outputFile = PJ(outputDirectory,"network.json.gz")

if(not os.path.exists(outputDirectory)):
		os.makedirs(outputDirectory)

with open(configFilename, "r") as fd:
		config = json.load(fd)


# "network":"data/network.json.gz"
# "transform":"absolute", //"absolute", "positive", "negative", "layered"
# "retain-weights":false,
# "threshold": "none"
# "percentile": "none"
# "strict-percentile": false
# "selection-transform": "none" //"none","absolute", "positive", "negative"
# "keep-zero-weights": false

class transformType(Enum):
	none = 0
	absolute = 1
	positive = 2
	negative = 3
	layered = 4


transform = None
if("transform" in config):
	if(config["transform"].lower() == "absolute"):
		transform = transformType.absolute
	elif(config["transform"].lower() == "positive"):
		transform = transformType.positive
	elif(config["transform"].lower() == "negative"):
		transform = transformType.negative
	elif(config["transform"].lower() == "layered"):
		transform = transformType.layered

selectionTransform = None
if("selection-transform" in config):
	if(config["selection-transform"].lower() == "absolute"):
		selectionTransform = transformType.absolute
	elif(config["selection-transform"].lower() == "positive"):
		selectionTransform = transformType.positive
	elif(config["selection-transform"].lower() == "negative"):
		selectionTransform = transformType.negative
	elif(config["selection-transform"].lower() == "none"):
		selectionTransform = transformType.none

if(selectionTransform is None):
	if(transform == transformType.layered):
		selectionTransform = transformType.absolute
	else:
		selectionTransform = transform



threshold = optional_number(config.get("threshold"), "threshold")
percentile = optional_number(config.get("percentile"), "percentile")
if percentile is not None and not 0 <= percentile <= 1:
	raise ValueError("percentile must be a fraction between 0 and 1 (e.g. 0.20)")
strictPercentile = bool(config.get("strict-percentile", False))


retainWeights = False
if("retain-weights" in config and config["retain-weights"] is not None):
	retainWeights = config["retain-weights"]


keepZeroWeight = False
if("keep-zero-weights" in config and config["keep-zero-weights"] is not None):
	keepZeroWeight = config["keep-zero-weights"]


networks = jgf.igraph.load(config["network"],compressed=True)

outputNetworks = []
for network in networks:
	originalEdgeCount = network.ecount()
	if("weight" in network.edge_attributes() and originalEdgeCount>0):
		
		if(transform == transformType.absolute):
			weights = np.abs(network.es["weight"])
		elif(transform == transformType.positive):
			weights = np.array(network.es["weight"])
			weights[weights<0] = 0
		elif(transform == transformType.negative):
			weights = -np.array(network.es["weight"])
			weights[weights<0] = 0
		else:
			weights = np.array(network.es["weight"])
		
		
		if(selectionTransform == transformType.absolute):
			selectionWeights = np.abs(network.es["weight"])
		elif(selectionTransform == transformType.positive):
			selectionWeights = np.array(network.es["weight"])
			selectionWeights[selectionWeights<0] = 0
		elif(selectionTransform == transformType.negative):
			selectionWeights = -np.array(network.es["weight"])
			selectionWeights[selectionWeights<0] = 0
		else:
			selectionWeights = np.array(network.es["weight"])
		

		if not keepZeroWeight:
			edgesSelection = (weights != 0) | (selectionWeights != 0)
		else:
			edgesSelection = np.ones(originalEdgeCount, dtype=bool)

		if threshold is not None:
			edgesSelection &= selectionWeights >= threshold

		if percentile == 0:
			edgesSelection[:] = False
		elif percentile is not None and percentile < 1 and np.any(edgesSelection):
			eligible = np.flatnonzero(edgesSelection)
			if strictPercentile:
				# Sorting only eligible edges prevents a filtered edge from taking a slot.
				# Python's stable sort breaks ties by the original edge order.
				ranked = sorted(eligible, key=lambda i: selectionWeights[i], reverse=True)
				selected = ranked[:int(round(percentile * len(eligible)))]
				edgesSelection[:] = False
				edgesSelection[selected] = True
			else:
				cutoff = np.quantile(selectionWeights[eligible], 1.0 - percentile)
				edgesSelection &= selectionWeights >= cutoff

		edgesToBeRemoved = np.where(~edgesSelection)[0]

		# layer
		if(transform == transformType.layered):
			network.es["layer"] = ["positive" if weight>0 else "negative" for weight in weights]
			network["edge-layer-weights"] = OrderedDict([
					("positive",1),
					("negative",-1)
				]
			)
			weights = np.abs(network.es["weight"])

		if(retainWeights):
			network.es["weight"] = weights
		else:
			del network.es["weight"]
			
		network.delete_edges(edgesToBeRemoved)

	outputNetworks.append(network)

jgf.igraph.save(outputNetworks,outputFile,compressed=True)
