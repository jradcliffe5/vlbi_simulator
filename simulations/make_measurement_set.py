from simms import simms
import os, glob, sys, ast
import numpy as np
from datetime import datetime, timedelta
from simulator_functions import headless, rmdirs, find_frequencies
import sys

import logging

logging.basicConfig(
	level=logging.INFO,
	format="%(asctime)s [%(levelname)s] %(message)s",
	handlers=[
		logging.FileHandler("logs/simulate_ms.log"),
		logging.StreamHandler()
	]
)

try:
	i = sys.argv.index("-c") + 2
except:
	i = 1
	pass

## Import inputs
inputs = headless(sys.argv[i+1])
output = str(inputs['output_path'])
try:
	prefix = str(inputs['prefix'])
except:
	logging.warning('Inputs not set, will default to sim')
	prefix='sim'

## Calculate bandwidths from datarates or directly
# First get datarates - bandwidth = datarate/npols/nbits/2
data_rate = float(inputs['data_rate'])
npols = float(inputs['npols'])
bits = float(inputs['bit_sampling'])
sefdkey, obs_freq = find_frequencies(inputs['obs_freq'], inputs.get('sefd_band', ''))

if npols >=2.:
	pols = 2.
	if npols == 4.:
		stokes ='RR RL LR LL'
	else:
		stokes='RR LL'
else:
	pols = 1.
	stokes = 'RR'
# Try to find bandwidth in MHz from input file else calculate data rate bw
try: 
	bw = float(inputs['bandwidth'])
except:
	bw = data_rate/pols/bits/2.
# Set low end of the frequency in GHz

freq0 = obs_freq-(bw/2000.)

## Get data formatting to control size
nchan= int(inputs['nchan'])
int_time = np.round(float(inputs['int_time']),5)

## Set up time on source, 12 hours used for mosaic simulations so an accurate primary beam can be inferred.
if inputs['mode'] == 'rms_map_mosaic':
	tos = 12
else:
	tos = float(inputs['total_time_on_source'])

## If making very wide-field images, we simply use vla-c array positions so we don't need to make massive images.
if (inputs['mode'] == "rms_maps") == True:
	itrf="%s/vlapos_sims.itrf"%output
else:
	itrf="%s/sims.itrf"%output

## Determine the pointing centre from field centre which should be also in casa format
pointing_centre = ast.literal_eval(inputs['field_centre'])

## Single pointing simms command
if sys.argv[i] == 'S':
	# Delete ms if it exists and MS variable
	rmdirs(['%s/%s.ms'%(output,prefix)])
	MS='%s/%s.ms'%(output,prefix)

	# Round the time on source as that was causing splits in scan lengths
	tos = np.round(tos,5)

	# Simms command
	logging.info('Making single pointing ms - %s.ms with the following parameters'%prefix)
	logging.info('Total time on source: %.2f hr, integration time = %.2f s'%(tos,int_time))
	logging.info('Bandwidth: %.6f MHz, number channels: %d'%(bw,nchan))
	simms.create_empty_ms(
	msname=MS,
	label=None,
	tel="EVN", # Set telescope name, doesn't matter at all really.
	pos=itrf, # Put in itrf file
	pos_type='ascii',
	ra=pointing_centre[0],
	dec=pointing_centre[1],
	synthesis=tos,
	scan_length=[tos],
	dtime=int_time,
	freq0="%.8fGHz"%freq0,
	dfreq="%.8fMHz"%(bw/np.round(float(nchan),5)),
	nchan="%d"%nchan,
	stokes=stokes,
	setlimits=False,
	elevation_limit=0,
	shadow_limit=0,
	outdir="./",
	nolog=False,
	coords='itrf',
	lon_lat=None,
	noup=False,
	nbands=1,
	direction=[],
	date=None,
	fromknown=False,
	feed='perfect R L',
	scan_lag=0,
	auto_corr=False,
	optimise_start=None
	)
elif sys.argv[1] == 'M':
	with open('%s/mosaic.csv'%inputs['output_path']) as f:
		lines = f.readlines()
	direction = []
	for i in lines:
		if not i.startswith('#'):
			line = i.split(" ")
			direction.append([line[2],line[4]])
	tos = float(inputs['total_time_on_source'])
	total_time = tos
	logging.info(total_time, total_time/float(len(direction)) , len(direction))
	synthesis = np.round(total_time/float(len(direction)),5)
	for i in range(len(direction)):
		logging.info('Making %s_mosaic_%s.ms with direction ra=%s, dec=%s'%(prefix,i,direction[i][0],direction[i][1]))
		rmdirs(['%s/%s_mosaic_%s.ms'%(output, prefix, i)])
		MS='%s/%s_mosaic_%s.ms'%(output, prefix, i)
		dt = datetime.strptime(inputs['time_start'], '%d %b %Y') #+ timedelta(hours=2/60+(0*total_time/float(len(direction))))
		simms.create_empty_ms(
		msname=MS,
		label=None,
		tel="EVN",
		pos=itrf,
		pos_type='ascii',
		ra=direction[i][0],
		dec=direction[i][1],
		direction=None,
		synthesis=synthesis,
		scan_length=[synthesis],
		dtime=int_time,
		freq0="%.8fGHz"%freq0,
		dfreq="%.8fMHz"%(bw/np.round(float(nchan),5)),
		nchan="%d"%nchan,
		stokes=stokes,
		setlimits=False,
		elevation_limit=0,
		shadow_limit=0,
		outdir="./",
		nolog=False,
		coords='itrf',
		lon_lat=None,
		noup=False,
		nbands=1,
		date=None,
		fromknown=False,
		feed='perfect R L',
		scan_lag=0,
		auto_corr=False,
		optimise_start=None
		)
else:
	logging.error('Something has gone wrong')
	sys.exit()