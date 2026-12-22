import os,sys,json,glob
from collections import OrderedDict
import numpy as np
from scipy import constants as c
import pandas as pd
# CASA 6
import casatools
from casatasks import *
casalog.showconsole(True)
from astropy.io import fits
from astropy.nddata.utils import Cutout2D
from astropy.wcs import WCS
from astropy import units as u
from skimage.transform import rotate, rescale
from simulator_functions import *
from simulator_functions import find_frequencies
casa6=True

from astropy.utils.exceptions import AstropyWarning
import warnings
warnings.simplefilter('ignore', category=AstropyWarning)

import logging

logging.basicConfig(
	level=logging.INFO,
	format="%(asctime)s [%(levelname)s] %(message)s",
	handlers=[
		logging.FileHandler("logs/add_noise.log"),
		logging.StreamHandler()
	]
)


def match_to_antenna_nos(ant_info,sefd_key,msfile):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	evn_SEFD = {}
	evn_diams = {}
	tb.open('%s/ANTENNA'%msfile)
	x = tb.getcol('NAME')
	tb.close()
	for i,j in enumerate(x):
		if ant_info[j]['SEFD'][sefd_key] == -1:
			logger.info('Antenna %s not got an SEFD.. exiting'%j)
			sys.exit()
		if ant_info[j]['diameter'][sefd_key] == -1:
			logger.info('Antenna %s not got an diameter.. exiting'%j)
			sys.exit()
		evn_SEFD[i] = ant_info[j]['SEFD'][sefd_key]
		evn_diams[i] = ant_info[j]['diameter'][sefd_key]
	return evn_SEFD, evn_diams

def P2R(radii, angles):
	return radii * np.exp(1j*angles)

def R2P(x):
	return np.abs(x), np.angle(x)

def calc_sefd(sefd1,sefd2,tint,dnu,sampeff):
	sefd_a = 1./np.sqrt(1./(float(sefd1)*float(sefd2)))
	return (1./(float(sampeff)))*(sefd_a)*(1./(np.sqrt(2*tint*dnu)))

def add_noise(msfile,datacolumn,evn_SEFD,adjust_time=1.0,complex_noise=False):
	tb = casatools.table()
	tb.open('%s'%msfile, nomodify=True)
	data = tb.getcol('%s'%datacolumn)
	if datacolumn == 'CORRECTED_DATA':
		weightnames = 'WEIGHT'
	elif datacolumn == 'DATA':
		weightnames = 'SIGMA'
	else:
		raise TypeError
	weights = tb.getcol('%s'%weightnames)
	antenna1 = tb.getcol('ANTENNA1')
	antenna2 = tb.getcol('ANTENNA2')
	tint = np.average(tb.getcol('EXPOSURE'))
	tb.close()
	
	if adjust_time!=1.0:
		tint=tint*adjust_time

	tb.open('%s/SPECTRAL_WINDOW'%msfile, nomodify=True)
	chan_width=np.average(tb.getcol('CHAN_WIDTH'))
	tb.close()
	for i in range(len(antenna1)):
		if complex_noise == True:
			sefd = calc_sefd(evn_SEFD[antenna1[i]],evn_SEFD[antenna2[i]],tint,chan_width,0.7)
			amps = np.random.normal(0.,sefd,np.shape(data[:,:,i]))+1j * np.random.normal(0.,sefd,np.shape(data[:,:,i]))
			data[:,:,i]=amps
			weights[:,i] = np.ones(weights[:,i].shape)/(sefd**2)
		else:
			sefd = calc_sefd(evn_SEFD[antenna1[i]],evn_SEFD[antenna2[i]],tint,chan_width,0.7)
			amps = np.abs(np.random.normal(0.,sefd,np.shape(data[:,:,i])))
			phase = ((np.pi+np.pi)*np.random.random_sample(np.shape(data[:,:,i])))-np.pi
			data[:,:,i]=P2R(amps,phase)
			weights[:,i] = np.ones(weights[:,i].shape)/(sefd**2)

	tb.open('%s'%msfile, nomodify=False)
	tb.putcol('%s'%datacolumn,data)
	tb.putcol('%s'%weightnames,weights)
	tb.close()

def check_elevation(msfile,custom_xyz=False):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	
	tb.open(msfile, nomodify=True)
	time_unique = np.unique(tb.getcol('TIME'))
	tb.close()

	tb.open(msfile+'/FIELD',nomodify=True)
	direction = np.squeeze(tb.getcol('PHASE_DIR'))
	tb.close()

	tb.open(msfile+'/ANTENNA',nomodify=True)
	station_names = tb.getcol('NAME')
	if custom_xyz == True:
		if 'mosaic' in msfile:
			df = pd.read_csv('sims.itrf',delimiter=" ", header=None,names=['X', 'Y', 'Z', 'dish_diam', 'station', 'mount'],index_col=False)
		else:
			df = pd.read_csv('sims.itrf',delimiter=" ", header=None,names=['X', 'Y', 'Z', 'dish_diam', 'station', 'mount'],index_col=False)
		pos = np.vstack([df['X'].to_numpy(),df['Y'].to_numpy(),df['Z'].to_numpy()]).T # (Nant, 3)
	else:
		pos = tb.getcol('POSITION').T # casatools returns (3, Nant)
	mount = tb.getcol('MOUNT')
	Nant = pos.shape[0]
	N = range(Nant)
	nbl = (Nant*(Nant-1))/2
	tb.close()

	ra = qa.quantity(direction[0], 'rad'); dec = qa.quantity(direction[1], 'rad')
	pointing = me.direction('j2000', ra, dec)
	start_time = me.epoch('utc', qa.quantity(time_unique[0], 's'))
	me.doframe(start_time)

	elevation_ant_matrix = np.zeros((Nant, time_unique.shape[0]))

	def antenna_elevation(antenna):
		x = qa.quantity(pos[antenna, 0], 'm')
		y = qa.quantity(pos[antenna, 1], 'm')
		z = qa.quantity(pos[antenna, 2], 'm')
		position = me.position('wgs84', x, y, z)
		me.doframe(position)
		sec2rad = 2 * np.pi / (24 * 3600.)
		hour_angle = me.measure(pointing, 'HADEC')['m0']['value'] +\
					 (time_unique-time_unique.min()) * sec2rad
		earth_radius = 6371000.0
		latitude = np.arcsin(pos[antenna, 2]/earth_radius)
		return np.arcsin(np.sin(latitude)*np.sin(direction[1])+np.cos(latitude)*np.cos(direction[1]) *
						 np.cos(hour_angle))

	for i in range(Nant):
		elevation_ant_matrix[i] = antenna_elevation(i)
	return elevation_ant_matrix

def write_flag(msfile, elevation_limit, elevation, baseline_dict):
	""" flag data if below user-specified elevation limit """
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	tb.open(msfile, nomodify=True)
	flag = tb.getcol('FLAG').T
	tb.close()

	tb.open(msfile+'/ANTENNA',nomodify=True)
	station_names = tb.getcol('NAME')
	pos = tb.getcol('POSITION').T # casatools returns (3, Nant)
	mount = tb.getcol('MOUNT')
	Nant = pos.shape[0]
	tb.close()
	for a0 in range(Nant):
		for a1 in range(Nant):
			if a1 > a0:
				flag_mask = np.invert(((elevation[a1] > elevation_limit) & (elevation[a0] > elevation_limit)) > 0)
				#print(flag_mask.reshape((flag[:,:,baseline_dict[(a0, a1)]].shape, 1, 1)))
				print(flag_mask.reshape((flag_mask.shape[0], 1, 1)).shape)
				flag[baseline_dict[(a0, a1)]] = flag_mask.reshape((flag_mask.shape[0], 1, 1))
	if ("JB" in station_names) & ("M2" in station_names):
		flagdata(vis=msfile,mode='manual',antenna="JB&M2")
	tb.open(msfile, nomodify=False)
	tb.putcol("FLAG", flag.T)
	tb.close()

def make_baseline_dictionary(msfile):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	tb.open(msfile, nomodify=True)
	A0 = tb.getcol('ANTENNA1')
	A1 = tb.getcol("ANTENNA2")
	ant_unique = np.unique(np.hstack((A0, A1)))
	tb.close()
	return dict([((x, y), np.where((A0 == x) & (A1 == y))[0])
				for x in ant_unique for y in ant_unique if y > x])

def calc_hpbw(x,diam,freq):
	x = (x/60.)*(np.pi/180.)
	wl = c.c/freq
	fwhm = wl/diam
	sigma = fwhm/(2*np.sqrt(2*np.log(2)))
	gaus = np.e**(-1*(x**2)/(2*sigma**2))
	return gaus
	
def calc_pb_corr(msfile,diam_ants,single_freq):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	
	arcmin_off = float(msfile.split('_')[1]) + (float(msfile.split('_')[2].split('.ms')[0])/60.)

	tb.open('%s/SPECTRAL_WINDOW'%msfile)
	nspw = len(tb.getcol("MEAS_FREQ_REF"))
	chan_freqs = tb.getcol('CHAN_FREQ').T
	if single_freq!=False:
		freq=np.mean(chan_freqs)
		chan_freqs=[freq]*nspw
	diams_ants2 = {}
	for i in diams_ants.keys():
		pb_freq={}
		for j in range(nspw):
			pb_freq[str(j)] = np.sqrt(calc_hpbw(x=arcmin_off,diam=diam_ants[i],freq=chan_freqs[j]))
		print(pb_freq)
		diams_ants2[i] = pb_freq

	datacolumn='MODEL_DATA'
	tb.open('%s'%msfile, nomodify=True)
	data = tb.getcol('%s'%datacolumn)
	antenna1 = tb.getcol('ANTENNA1')
	antenna2 = tb.getcol('ANTENNA2')
	spw_id = tb.getcol('DATA_DESC_ID')
	tint = np.average(tb.getcol('EXPOSURE'))
	tb.close()
	for i in range(len(antenna1)):
		amps, phase = R2P(data[:,:,i])
		amps = amps*(diams_ants2[antenna1[i]][str(spw_id[i])]*diams_ants2[antenna2[i]][str(spw_id[i])])
		data[:,:,i]=P2R(amps,phase)
	tb.open('%s'%msfile, nomodify=False)
	tb.putcol('%s'%datacolumn,data)
	tb.close()
	return

def parallacticAngle(msfile,times):
	#measure = pm.measures()
	#tab = pt.table(msfile, readonly=True,ack=False)
	#field_tab = pt.table(tab.getkeyword('FIELD'),ack=False)
	#direction = np.squeeze(field_tab.getcol('PHASE_DIR'))
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	time_unique = times

	tb.open(msfile+'/FIELD',nomodify=True)
	direction = np.squeeze(tb.getcol('PHASE_DIR'))
	tb.close()

	tb.open(msfile+'/ANTENNA',nomodify=True)
	station_names = tb.getcol('NAME')
	pos = tb.getcol('POSITION').T
	mount = tb.getcol('MOUNT')
	Nant = pos.shape[0]
	N = range(Nant)
	nbl = (Nant*(Nant-1))/2
	tb.close()

	ra = qa.quantity(direction[0], 'rad'); dec = qa.quantity(direction[1], 'rad')
	pointing = me.direction('j2000', ra, dec)
	start_time = me.epoch('utc', qa.quantity(time_unique[0], 's'))
	me.doframe(start_time)

	parallactic_ant_matrix = np.zeros((Nant, time_unique.shape[0]))

	def antenna_para(antenna):
		x = qa.quantity(pos[antenna, 0], 'm')
		y = qa.quantity(pos[antenna, 1], 'm')
		z = qa.quantity(pos[antenna, 2], 'm')
		position = me.position('wgs84', x, y, z)
		me.doframe(position)
		sec2rad = 2 * np.pi / (24 * 3600.)
		hour_angle = me.measure(pointing, 'HADEC')['m0']['value'] +\
					 (time_unique-time_unique.min()) * sec2rad
		earth_radius = 6371000.0
		latitude = np.arcsin(pos[antenna, 2]/earth_radius)
		return np.arctan2(np.sin(hour_angle)*np.cos(latitude), (np.cos(direction[1])*np.sin(latitude)-np.cos(hour_angle)*np.cos(latitude)*np.sin(direction[1])))

	for i in range(Nant):
		if mount[i] == 'EQUATORIAL':
			parallactic_ant_matrix[i] = np.zeros(time_unique.shape)
		else:
			parallactic_ant_matrix[i] = antenna_para(i)*(180./np.pi)
	return parallactic_ant_matrix

def calc_pb_synthetic(msfile,diam_ants,single_freq,array):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	degree_off = float(msfile.split('_')[1]) + (float(msfile.split('_')[2].split('.ms')[0])/60.)
	degree_off = degree_off/60.
	print('times')
	tb.open('%s'%msfile)
	t = tb.getcol('TIME')
	t = [np.min(t),np.max(t)]
	t = np.arange(t[0],t[1],3600)
	print(len(t))
	tb.close()
	print('parang')
	para_angle = parallacticAngle(msfile,t)
	print(np.max(para_angle),np.min(para_angle),np.shape(para_angle))
	if os.path.exists('../random_feed_rotation_%s.npy'%array):
		angle = np.load('../random_feed_rotation_%s.npy'%array)
		for i in range(np.shape(para_angle)[0]):
			para_angle[i,:] = (angle[i] + para_angle[i,:] + 180) % (2*180) - 180
	else:
		angle = np.random.default_rng().uniform(low=-180, high=180, size=(np.shape(para_angle)[0]))
		np.save('../random_feed_rotation_%s.npy'%array,angle)
		for i in range(np.shape(para_angle)[0]):
			para_angle[i,:] = (angle[i] + para_angle[i,:] + 180) % (2*180) - 180
	
	tb.open('%s/SPECTRAL_WINDOW'%msfile)
	nspw = len(tb.getcol("MEAS_FREQ_REF"))
	chan_freqs = tb.getcol('CHAN_FREQ').T
	tb.close()
	if single_freq!=False:
		freq=np.mean(chan_freqs)
		chan_freqs=[freq]*nspw

	datacolumn='MODEL_DATA'
	tb.open('%s'%msfile, nomodify=True)
	data = tb.getcol('%s'%datacolumn)
	times = tb.getcol('TIME')
	antenna1 = tb.getcol('ANTENNA1')
	antenna2 = tb.getcol('ANTENNA2')
	spw_id = tb.getcol('DATA_DESC_ID')
	tint = np.average(tb.getcol('EXPOSURE'))
	tb.close()
	print('rescale')
	for k in range(len(t)):
		diams_ants2 = {}
		for o,i in enumerate(diams_ants.keys()):
			pb_freq={}
			for j in range(nspw):
				print(k,o,j)
				pb_freq[str(j)] = rescale_synthetic_HPBW(header=[180.,60+degree_off],c_freq=chan_freqs[j],diameter=diam_ants[i],vmodel='%s_voltage_response_100.0m.fits'%msfile,a_term_upscale=8,phase_centre=[180.,60.],para_angle=para_angle[o,k])
				print('Ant %d (%s), time %.10e, freq %d, pbcor %.5f'%(o,i,t[k],chan_freqs[j],pb_freq[str(j)]))
				#pb_freq[str(j)] = np.sqrt(calc_hpbw(x=degree_off,diam=diam_ants[i],freq=chan_freqs[j]))
			diams_ants2[i] = pb_freq
	
		if k == (len(t)-1):
			sub_ant1 = antenna1[(times>=t[k])]
			sub_ant2 = antenna2[(times>=t[k])]
			sub_data = data[:,:,(times>=t[k])]
		else:
			sub_ant1 = antenna1[((times>=t[k])&(times<t[k+1]))]
			sub_ant2 = antenna2[((times>=t[k])&(times<t[k+1]))]
			sub_data = data[:,:,((times>=t[k])&(times<t[k+1]))]
		for i in range(len(sub_ant1)):
			amps, phase = R2P(sub_data[:,:,i])
			amps = amps*(diams_ants2[sub_ant1[i]][str(spw_id[i])]*diams_ants2[sub_ant2[i]][str(spw_id[i])])
			sub_data[:,:,i]=P2R(amps,phase)
		if k == (len(t)-1):
			data[:,:,(times>=t[k])] = sub_data
		else:
			data[:,:,((times>=t[k])&(times<t[k+1]))] = sub_data
	tb.open('%s'%msfile, nomodify=False)
	tb.putcol('%s'%datacolumn,data)
	tb.close()
	return

def rescale_synthetic_HPBW(header,c_freq,diameter,vmodel,a_term_upscale,phase_centre,para_angle):
	tb = casatools.table()
	qa = casatools.quanta()
	me = casatools.measures()
	try:
		### Set sizes
		size = np.array([header['NAXIS1'],header['NAXIS2']])
		cdelt = np.array([header['CDELT1']*a_term_upscale,header['CDELT2']*a_term_upscale])
		centre = np.array([header['CRVAL1'],header['CRVAL2']])
		total_size = size*cdelt
		#print('Header found')
		ret_singular = False
	except:
		#print('No header found reverting to some default values')
		size = [512,512]
		cdelt = [1.388888888889e-07,1.388888888889e-07]
		centre = [header[0],header[1]]
		ret_singular = True
	
	### Open voltage model
	#print('open fits')
	hdu = fits.open(vmodel)
	vhead = hdu[0].header
	#print('reorder fits')
	vdata = hdu[0].data.squeeze()
	vdata = vdata.byteswap().newbyteorder()
	hdu.close()
	
	### Rotate data
	#try:
	#print('sklearn rotate')
	ct = np.where(vdata==vdata.max())
	#print('rotate')
	#print(vdata.shape,para_angle,ct[0][0],ct[1][0])
	vdata = rotate(image=vdata,angle=para_angle,center=[ct[0][0],ct[1][0]])
	#except:
	#from scipy.ndimage import rotate
	#print('scipy rotate')
	#vdata = rotate(input=vdata,angle=para_angle,reshape=False)
	
	### Rescale model to diameter
	vhead['CDELT1'] = vhead['CDELT1']*(vhead['DIAMETER']/diameter)
	vhead['CDELT2'] = vhead['CDELT2']*(vhead['DIAMETER']/diameter)
	
	### Rescale model to frequency
	vhead['CDELT1'] = vhead['CDELT1']*(vhead['CRVAL3']/c_freq)
	vhead['CDELT2'] = vhead['CDELT2']*(vhead['CRVAL3']/c_freq)
	
	### Set phase centres
	vhead['CRVAL1'] = phase_centre[0]
	vhead['CRVAL2'] = phase_centre[1]
	
	#print('wcs')
	### Set cutout re-sampling
	wcs = WCS(vhead,naxis=2)
	#print('wcs convert')
	centre_p = wcs.all_world2pix(centre[0]*u.deg,centre[1]*u.deg,0)
	
	scale = vhead['CDELT1']/np.abs(cdelt[0])
	
	## Add hard total pixel scaling factor 
	# (bigger machines can have > 2e4 but probably overkill)
	sz=2000
	while scale*sz > 2e4:
		sz = int(sz-2)
		if sz < 2:
			print("error size less than 2")
			sys.exit()
	hdu_cut = Cutout2D(data=vdata,wcs=wcs,\
			 position=[centre_p[0],centre_p[1]],\
			 size=[sz,sz])
	
	
	## Adjust scales to take this into account
	vhead = hdu_cut.wcs.to_header()
	vhead['CDELT1'] = vhead['CDELT1']/scale
	vhead['CDELT2'] = vhead['CDELT2']/scale
	vhead['CRPIX1'] = vhead['CRPIX1']*scale
	vhead['CRPIX2'] = vhead['CRPIX2']*scale
	
	data = rescale(hdu_cut.data,scale)
	wcs = WCS(vhead,naxis=2)
	centre_p = wcs.all_world2pix(centre[0]*u.deg,centre[1]*u.deg,0)
	hdu_cut = Cutout2D(data=data,
						wcs=wcs,\
						position=[centre_p[0],centre_p[1]],\
						 size=size)

	if ret_singular == False:
		return hdu_cut.data
	else:
		hc = hdu_cut.data.shape
		return hdu_cut.data[int(hc[0]/2),int(hc[1]/2)]

def add_pt_src(msfile,pt_flux):
	tb = casatools.table()
	cl = casatools.componentlist()
	tb.open(msfile+'/SOURCE')
	direc = tb.getcol('DIRECTION')
	direc = direc.T[0]
	tb.close()
	print('J2000 %srad %srad'%(direc[0],direc[1]))
	cl.addcomponent(flux=pt_flux, fluxunit='Jy',shape='point', dir='J2000 %srad %srad'%(direc[0],direc[1]))
	os.system('rm -r %s.cl'%msfile)
	cl.rename('%s.cl'%msfile)
	cl.close()
	ft(vis=msfile,complist='%s.cl'%msfile,usescratch=True)
	uvsub(vis=msfile,reverse=True)
	os.system('rm -r %s.cl'%msfile)

## Imports input_file
try:
	i = sys.argv.index("-c") + 2
except:
	i = 1
	pass

inputs = headless(sys.argv[i+1])

sefd_key, obs_freq = find_frequencies(inputs['obs_freq'], inputs.get('sefd_band', ''))

use_complex = True ## Always adopt this as it is correct

## Load sefds and diameters
f = open('%s/simulations/ant_info.json'%inputs['repo_path'],)
ant_info = json.load(f)
f.close()

if sys.argv[i] == 'S':
	ms = '%s/%s.ms'%(inputs['output_path'],inputs['prefix'])
elif sys.argv[i].startswith('M'):
	ms = '%s/%s_mosaic_%s.ms'%(inputs['output_path'],inputs['prefix'],sys.argv[i].split('M')[1])
else:
	logging.error('Incorrect input')
	sys.exit()

adjust_time = float(inputs['time_multiplier'])

logging.info('Clearing calibration')
clearcal(vis=ms)

logging.info('Write elevation dependent flags')
elev_limit = np.radians(float(inputs.get('elevation_limit', 0) or 0)) # inputs in deg, elevations in rad
logging.info('Elevation limit %.1f deg'%np.degrees(elev_limit))
write_flag(ms,elev_limit,check_elevation(ms,custom_xyz=True),make_baseline_dictionary(ms))

logging.info('Match antennae to sefds')
sefd_ants, diams_ants = match_to_antenna_nos(ant_info,sefd_key,ms)

logging.info('Add simple noise')
add_noise(msfile=ms,datacolumn='CORRECTED_DATA',evn_SEFD=sefd_ants,adjust_time=adjust_time,complex_noise=use_complex)



if (inputs['mode']=='ms_image') or (inputs['mode']=='rms_map'):
	logging.info('Making image')
	rmdirs(glob.glob('%s_IM.*'%ms.split('.ms')[0]))

	imsize = int(inputs['size'])
	cell = str(inputs['cell'])
	if cell == 'auto':
		tb = casatools.table()
		tb.open('%s/SPECTRAL_WINDOW'%ms)
		bw = np.sum(tb.getcol('TOTAL_BANDWIDTH'))
		high_freq = tb.getcol('CHAN_FREQ')[0][0]+bw
		tb.close()
		mst = casatools.ms()
		mst.open(ms)
		max_uv = mst.getdata('uvdist')['uvdist'].max()
		mst.close()
		cell = "%.4fmas"%(((c.c/high_freq)/max_uv)*(180./np.pi)*(3.6e6/5.))

	if inputs['mode'] == "rms_map":
		niter = 1
		if cell == 'auto':
			os.system('sed -i \'s/-scale[[:space:]]\{1,\}auto/-scale %s/g\' %s'%(cell,glob.glob('job_single_pointing_pb.*')[0]))
	else:
		niter = 10000
	tclean(vis=ms,
		imagename='%s_IM'%ms.split('.ms')[0],
		cell=cell,
		imsize=[imsize,imsize],
		deconvolver='clarkstokes',
		niter=niter,
		nsigma=3,
		usemask='user',
		pblimit=1e-10)